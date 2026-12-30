"""The HTTP API. Static files are served by Workers Static Assets and never reach this code."""

import hashlib
import secrets
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request, Response

from . import schemas
from .database import Conflict, D1Database, Database, Row
from .matching import Person, compatibility, pair_up, rank
from .personas import PERSONAS
from .questions import QUESTIONS

MAX_MEMBERS = 50
CIRCLE_LIFETIME_DAYS = 180
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I to misread
CODE_LENGTH = 10  # 50 bits: guessing a live circle stays infeasible

app = FastAPI(
    title="Friend Finder",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)


@app.middleware("http")
async def private_responses(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


# Every dependency and route is `async`: Python Workers have no threads for FastAPI to use.
async def database(request: Request) -> Database:
    binding = getattr(request.scope["env"], "DB", None)
    if binding is None:
        raise HTTPException(503, "This deployment has no database. Try it alone instead.")
    return D1Database(binding)


async def _rate_limit(request: Request, binding: str) -> None:
    """Uses a Workers rate limiting binding, keyed by client address."""
    limiter = getattr(request.scope.get("env"), binding, None)
    if limiter is None:
        return
    client = request.headers.get("cf-connecting-ip", "local")
    if not (await limiter.limit(key=client)).success:
        raise HTTPException(429, "Too many requests. Try again in a minute.")


async def rate_limit(request: Request) -> None:
    await _rate_limit(request, "WRITE_LIMIT")


async def read_rate_limit(request: Request) -> None:
    # Separate budget: probing codes must not eat the create/join allowance.
    await _rate_limit(request, "READ_LIMIT")


DB = Annotated[Database, Depends(database)]
Code = Annotated[str, Path(pattern=f"^[{CODE_ALPHABET}]{{{CODE_LENGTH}}}$")]


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def encode(answers: list[int]) -> str:
    return "".join(map(str, answers))


def decode(answers: str) -> tuple[int, ...]:
    return tuple(map(int, answers))


async def circle_or_404(db: Database, code: str) -> Row:
    # Expiry is enforced on access, not only swept when a new circle is created:
    # an old circle must stop working even if nobody creates another one.
    await db.run(
        "DELETE FROM circles WHERE code = ?1 AND created_at < datetime('now', ?2)",
        code,
        f"-{CIRCLE_LIFETIME_DAYS} days",
    )
    rows = await db.all("SELECT name FROM circles WHERE code = ?1", code)
    if not rows:
        raise HTTPException(404, "No circle has that code.")
    return rows[0]


@app.get("/api/survey")
async def survey() -> schemas.Survey:
    return schemas.Survey(questions=QUESTIONS, emoji=schemas.EMOJI)


@app.post("/api/try")
async def try_it(body: schemas.TryIt) -> list[schemas.Match]:
    """Match against made-up characters. Stores nothing."""
    people = [Person(i, answers) for i, (_, _, answers) in enumerate(PERSONAS)]
    return [
        schemas.Match(
            nickname=PERSONAS[p.id][0],
            emoji=PERSONAS[p.id][1],
            percent=compatibility(body.answers, p.answers),
            answers=list(p.answers),
        )
        for p, _ in rank(Person(-1, tuple(body.answers)), people)
    ]


@app.post("/api/circles", status_code=201, dependencies=[Depends(rate_limit)])
async def create_circle(body: schemas.NewCircle, db: DB) -> schemas.CircleCreated:
    # Old circles are cleared as new ones arrive, so no scheduled job is needed.
    await db.run(
        "DELETE FROM circles WHERE created_at < datetime('now', ?1)",
        f"-{CIRCLE_LIFETIME_DAYS} days",
    )
    for _ in range(5):
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        try:
            await db.run("INSERT INTO circles (code, name) VALUES (?1, ?2)", code, body.name)
        except Conflict:
            continue  # astronomically unlikely, but a collision is not a 500
        return schemas.CircleCreated(code=code)
    raise HTTPException(503, "Could not create a circle. Try again.")


@app.get("/api/circles/{code}", dependencies=[Depends(read_rate_limit)])
async def read_circle(code: Code, db: DB) -> schemas.Circle:
    """What anyone with the link may see before joining: no names, only a head count."""
    circle = await circle_or_404(db, code)
    rows = await db.all("SELECT COUNT(*) AS n FROM members WHERE circle_code = ?1", code)
    return schemas.Circle(name=circle["name"], member_count=rows[0]["n"])


@app.post("/api/circles/{code}/members", status_code=201, dependencies=[Depends(rate_limit)])
async def join(code: Code, body: schemas.NewMember, db: DB) -> schemas.Joined:
    await circle_or_404(db, code)
    token = secrets.token_urlsafe(24)
    try:
        # The head count is checked inside the INSERT, so two people joining at the same
        # moment cannot both take the last place.
        added = await db.run(
            "INSERT INTO members (circle_code, nickname, emoji, answers, token_hash) "
            "SELECT ?1, ?2, ?3, ?4, ?5 "
            "WHERE (SELECT COUNT(*) FROM members WHERE circle_code = ?1) < ?6",
            code,
            body.nickname,
            body.emoji,
            encode(body.answers),
            token_hash(token),
            MAX_MEMBERS,
        )
    except Conflict:
        raise HTTPException(409, "Someone in this circle already uses that nickname.") from None
    if not added:
        raise HTTPException(409, "This circle is full.")
    return schemas.Joined(token=token)


async def bearer(authorization: Annotated[str, Header()] = "") -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Join the circle to see its results.")
    return token


Token = Annotated[str, Depends(bearer)]


@app.get("/api/circles/{code}/me", dependencies=[Depends(read_rate_limit)])
async def results(code: Code, token: Token, db: DB) -> schemas.Results:
    circle = await circle_or_404(db, code)
    rows = await db.all(
        "SELECT id, nickname, emoji, answers, token_hash FROM members "
        "WHERE circle_code = ?1 ORDER BY id",
        code,
    )
    mine = token_hash(token)
    me = next((r for r in rows if secrets.compare_digest(r["token_hash"], mine)), None)
    if me is None:
        raise HTTPException(401, "Join the circle to see its results.")

    by_id = {r["id"]: r for r in rows}
    people = [Person(r["id"], decode(r["answers"])) for r in rows]

    def member(person_id: int) -> schemas.Member:
        row = by_id[person_id]
        return schemas.Member(nickname=row["nickname"], emoji=row["emoji"])

    my_answers = decode(me["answers"])
    return schemas.Results(
        circle=circle["name"],
        me=member(me["id"]),
        my_answers=list(my_answers),
        matches=[
            schemas.Match(
                **member(p.id).model_dump(),
                percent=compatibility(my_answers, p.answers),
                answers=list(p.answers),
            )
            for p, _ in rank(Person(me["id"], my_answers), people)
        ],
        groups=[[member(i) for i in group] for group in pair_up(people)],
    )


@app.delete("/api/circles/{code}/me", status_code=204)
async def leave(code: Code, token: Token, db: DB) -> None:
    removed = await db.run(
        "DELETE FROM members WHERE circle_code = ?1 AND token_hash = ?2", code, token_hash(token)
    )
    if not removed:
        raise HTTPException(401, "You are not a member of this circle.")
