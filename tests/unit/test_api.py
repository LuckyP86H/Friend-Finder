"""The API against a real SQLite database built from the same migration D1 runs."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from friendfinder import api
from friendfinder.database import Conflict, Row

MIGRATIONS = Path(__file__).parents[2] / "migrations"
ANSWERS = [3] * 10


class SQLiteDatabase:
    def __init__(self) -> None:
        self.db = sqlite3.connect(":memory:", check_same_thread=False, autocommit=True)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            self.db.executescript(migration.read_text())

    async def all(self, sql: str, *params: str | int) -> list[Row]:
        return [dict(row) for row in self.db.execute(sql, params)]

    async def run(self, sql: str, *params: str | int) -> int:
        try:
            return self.db.execute(sql, params).rowcount
        except sqlite3.IntegrityError as error:
            raise Conflict from error


@pytest.fixture
def db() -> SQLiteDatabase:
    return SQLiteDatabase()


@pytest.fixture
def client(db: SQLiteDatabase) -> Iterator[TestClient]:
    api.app.dependency_overrides[api.database] = lambda: db
    api.app.dependency_overrides[api.rate_limit] = lambda: None
    api.app.dependency_overrides[api.read_rate_limit] = lambda: None
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def new_circle(client: TestClient) -> str:
    response = client.post("/api/circles", json={"name": "Platform team"})
    assert response.status_code == 201
    code: str = response.json()["code"]
    return code


def join(client: TestClient, code: str, nickname: str, answers: list[int] = ANSWERS) -> str:
    response = client.post(
        f"/api/circles/{code}/members",
        json={"nickname": nickname, "emoji": "🦊", "answers": answers},
    )
    assert response.status_code == 201, response.text
    token: str = response.json()["token"]
    return token


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_survey_has_ten_questions(client: TestClient) -> None:
    assert len(client.get("/api/survey").json()["questions"]) == 10


def test_full_journey(client: TestClient) -> None:
    code = new_circle(client)
    ana = join(client, code, "Ana")
    join(client, code, "Bo", [3] * 9 + [4])
    join(client, code, "Cy", [5] * 10)

    assert client.get(f"/api/circles/{code}").json() == {
        "name": "Platform team",
        "member_count": 3,
    }
    results = client.get(f"/api/circles/{code}/me", headers=auth(ana)).json()
    assert [(m["nickname"], m["percent"]) for m in results["matches"]] == [("Bo", 98), ("Cy", 50)]
    assert [sorted(m["nickname"] for m in g) for g in results["groups"]] == [["Ana", "Bo", "Cy"]]

    assert client.delete(f"/api/circles/{code}/me", headers=auth(ana)).status_code == 204
    assert client.get(f"/api/circles/{code}/me", headers=auth(ana)).status_code == 401
    assert client.get(f"/api/circles/{code}").json()["member_count"] == 2


def test_results_need_a_token_from_this_circle(client: TestClient) -> None:
    first, second = new_circle(client), new_circle(client)
    token = join(client, first, "Ana")
    assert client.get(f"/api/circles/{first}/me").status_code == 401
    assert client.get(f"/api/circles/{first}/me", headers=auth("nope")).status_code == 401
    assert client.get(f"/api/circles/{second}/me", headers=auth(token)).status_code == 401
    assert client.delete(f"/api/circles/{second}/me", headers=auth(token)).status_code == 401


def test_tokens_are_stored_only_as_hashes(client: TestClient, db: SQLiteDatabase) -> None:
    token = join(client, new_circle(client), "Ana")
    stored = db.db.execute("SELECT token_hash FROM members").fetchone()[0]
    assert stored == api.token_hash(token) != token


def test_nickname_is_unique_within_a_circle_ignoring_case(client: TestClient) -> None:
    code = new_circle(client)
    join(client, code, "Ana")
    response = client.post(
        f"/api/circles/{code}/members",
        json={"nickname": "  ana ", "emoji": "🦊", "answers": ANSWERS},
    )
    assert response.status_code == 409
    join(client, new_circle(client), "Ana")


def test_a_full_circle_takes_nobody_else(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "MAX_MEMBERS", 2)
    code = new_circle(client)
    join(client, code, "Ana")
    join(client, code, "Bo")
    response = client.post(
        f"/api/circles/{code}/members",
        json={"nickname": "Cy", "emoji": "🦊", "answers": ANSWERS},
    )
    assert (response.status_code, response.json()["detail"]) == (409, "This circle is full.")


@pytest.mark.parametrize(
    "change",
    [
        {"nickname": "   "},
        {"nickname": "x" * 25},
        {"nickname": "a\u0007b"},
        {"emoji": "<img>"},
        {"answers": [3] * 9},
        {"answers": [6] * 10},
        {"answers": ["3"] * 10},
        {"answers": [3.5] * 10},
        {"extra": 1},
    ],
)
def test_bad_input_is_rejected(client: TestClient, change: dict[str, object]) -> None:
    body = {"nickname": "Ana", "emoji": "🦊", "answers": ANSWERS} | change
    assert client.post(f"/api/circles/{new_circle(client)}/members", json=body).status_code == 422


def test_unknown_and_malformed_codes(client: TestClient) -> None:
    assert client.get("/api/circles/ABCDEFGHJK").status_code == 404
    assert client.get("/api/circles/nope").status_code == 422


def test_old_circles_are_removed_with_their_members(client: TestClient, db: SQLiteDatabase) -> None:
    old = new_circle(client)
    join(client, old, "Ana")
    db.db.execute("UPDATE circles SET created_at = datetime('now', '-181 days')")
    new_circle(client)
    assert client.get(f"/api/circles/{old}").status_code == 404
    assert db.db.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0


def test_try_it_ranks_made_up_people_and_stores_nothing(
    client: TestClient, db: SQLiteDatabase
) -> None:
    matches = client.post("/api/try", json={"answers": ANSWERS}).json()
    assert matches[0]["nickname"] == "The Easygoing One"
    assert [m["percent"] for m in matches] == sorted((m["percent"] for m in matches), reverse=True)
    assert db.db.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0
    assert client.get("/api/survey").headers["cache-control"] == "no-store"


class Limiter:
    def __init__(self, allow: int) -> None:
        self.allow = allow
        self.keys: list[str] = []

    async def limit(self, key: str) -> SimpleNamespace:
        self.keys.append(key)
        return SimpleNamespace(success=len(self.keys) <= self.allow)


def test_writes_are_rate_limited_by_client_address(db: SQLiteDatabase) -> None:
    limiter = Limiter(allow=1)
    api.app.dependency_overrides[api.database] = lambda: db

    async def with_env(scope, receive, send):  # type: ignore[no-untyped-def]
        await api.app({**scope, "env": SimpleNamespace(WRITE_LIMIT=limiter)}, receive, send)

    client = TestClient(with_env)
    headers = {"cf-connecting-ip": "203.0.113.7"}
    assert client.post("/api/circles", json={"name": "A"}, headers=headers).status_code == 201
    assert client.post("/api/circles", json={"name": "B"}, headers=headers).status_code == 429
    assert limiter.keys == ["203.0.113.7"] * 2
    api.app.dependency_overrides.clear()


def test_without_a_database_the_api_says_so() -> None:
    async def with_env(scope, receive, send):  # type: ignore[no-untyped-def]
        await api.app({**scope, "env": SimpleNamespace()}, receive, send)

    assert TestClient(with_env).get("/api/circles/ABCDEFGHJK").status_code == 503


def test_expired_circle_stops_working_without_a_new_circle(
    client: TestClient, db: SQLiteDatabase
) -> None:
    old = new_circle(client)
    token = join(client, old, "Ana")
    db.db.execute("UPDATE circles SET created_at = datetime('now', '-181 days')")
    # No new circle is created: access itself must enforce the 180 days.
    assert client.get(f"/api/circles/{old}").status_code == 404
    assert client.get(f"/api/circles/{old}/me", headers=auth(token)).status_code == 404
    assert db.db.execute("SELECT COUNT(*) FROM members").fetchone()[0] == 0


def test_create_retries_when_a_code_collides(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    existing = new_circle(client)
    draws = iter(existing + "ZZZZZZZZZZ")
    monkeypatch.setattr(api.secrets, "choice", lambda alphabet: next(draws))
    created = new_circle(client)
    assert created == "ZZZZZZZZZZ" != existing


def test_checking_codes_is_rate_limited_separately(db: SQLiteDatabase) -> None:
    limiter = Limiter(allow=1)
    api.app.dependency_overrides[api.database] = lambda: db

    async def with_env(scope, receive, send):  # type: ignore[no-untyped-def]
        await api.app({**scope, "env": SimpleNamespace(READ_LIMIT=limiter)}, receive, send)

    client = TestClient(with_env)
    headers = {"cf-connecting-ip": "203.0.113.7"}
    assert client.get("/api/circles/ABCDEFGHJK", headers=headers).status_code == 404
    assert client.get("/api/circles/ABCDEFGHJK", headers=headers).status_code == 429
    api.app.dependency_overrides.clear()


@pytest.mark.parametrize("path", ["", "/me"])
def test_every_way_of_checking_a_code_is_read_limited(db: SQLiteDatabase, path: str) -> None:
    limiter = Limiter(allow=0)
    api.app.dependency_overrides[api.database] = lambda: db

    async def with_env(scope, receive, send):  # type: ignore[no-untyped-def]
        await api.app({**scope, "env": SimpleNamespace(READ_LIMIT=limiter)}, receive, send)

    response = TestClient(with_env).get(
        f"/api/circles/ABCDEFGHJK{path}", headers={"Authorization": "Bearer made-up"}
    )
    assert response.status_code == 429
    api.app.dependency_overrides.clear()
