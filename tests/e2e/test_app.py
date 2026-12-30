from collections.abc import Callable, Iterator

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Browser, Page, expect

OpenPage = Callable[[str], Page]


@pytest.fixture(params=["light", "dark"])
def scheme(request: pytest.FixtureRequest) -> str:
    return str(request.param)


@pytest.fixture
def open_page(browser: Browser, base_url: str) -> Iterator[OpenPage]:
    """Each call is a separate visitor. Fails the test on any script or CSP error."""
    contexts, errors = [], []

    def opener(path: str = "/", **options: object) -> Page:
        context = browser.new_context(base_url=base_url, **options)  # type: ignore[arg-type]
        contexts.append(context)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda m: errors.append(m.text) if "Content Security Policy" in m.text else None,
        )
        page.goto(path)
        return page

    yield opener
    for context in contexts:
        context.close()
    assert errors == []


def assert_accessible(page: Page) -> None:
    violations = Axe().run(page).response["violations"]
    assert [(v["id"], v["nodes"][0]["html"]) for v in violations] == []


def answer_all(page: Page, value: int) -> None:
    for i in range(10):
        page.locator(f"input[name=q{i}][value='{value}']").check()


def join(page: Page, nickname: str, value: int) -> None:
    page.get_by_label("Nickname").fill(nickname)
    page.get_by_role("radio", name="🐙").check()
    answer_all(page, value)
    page.get_by_role("button", name="See my matches").click()


def create_circle(page: Page, name: str) -> str:
    page.get_by_label("Name your circle").fill(name)
    page.get_by_role("button", name="Create circle").click()
    expect(page.get_by_role("heading", name=f"Join {name}")).to_be_visible()
    return "/?" + page.url.split("?", 1)[1]


def test_two_people_match_and_one_leaves(open_page: OpenPage) -> None:
    ana = open_page("/")
    link = create_circle(ana, "Platform team")
    join(ana, "Ana", 3)
    expect(ana.get_by_text("Nobody else has joined yet")).to_be_visible()

    bo = open_page(link)
    expect(bo.get_by_text("1 person has joined")).to_be_visible()
    join(bo, "ana", 4)
    expect(bo.get_by_role("alert")).to_contain_text("already uses that nickname")
    join(bo, "Bo", 4)
    expect(bo.locator("#matches li")).to_contain_text("🐙 Ana 75% match")

    ana.get_by_role("button", name="Refresh").click()
    expect(ana.locator("#matches li")).to_contain_text("🐙 Bo 75% match")
    expect(ana.locator("#groups li")).to_have_text("🐙 Ana  +  🐙 Bo")
    ana.get_by_text("Compare answers").click()
    expect(ana.get_by_role("row")).to_have_count(11)

    ana.reload()
    expect(ana.get_by_role("heading", name="Platform team: hello, 🐙 Ana")).to_be_visible()

    ana.on("dialog", lambda dialog: dialog.accept())
    ana.get_by_role("button", name="Leave and delete my answers").click()
    expect(ana.get_by_role("heading", name="Join Platform team")).to_be_visible()
    bo.get_by_role("button", name="Refresh").click()
    expect(bo.get_by_text("Nobody else has joined yet")).to_be_visible()


def test_nicknames_are_shown_as_text(open_page: OpenPage) -> None:
    page = open_page("/")
    link = create_circle(page, "<b>bold</b>")
    join(page, "<img src=x onerror=a()>", 2)
    expect(page.get_by_role("heading", level=1)).to_contain_text("<b>bold</b>")
    other = open_page(link)
    join(other, "Bo", 2)
    expect(other.locator("#matches li")).to_contain_text("<img src=x onerror=a()> 100% match")
    expect(other.locator("main img, main b")).to_have_count(0)


def test_try_it_alone(open_page: OpenPage) -> None:
    page = open_page("/")
    page.get_by_role("button", name="Or try it alone first").click()
    expect(page.get_by_label("Nickname")).to_be_hidden()
    answer_all(page, 3)
    page.get_by_role("button", name="See my matches").click()
    expect(page.locator("#matches li").first).to_contain_text("The Easygoing One")
    expect(page.locator("#matches li")).to_have_count(6)


def test_unknown_circle(open_page: OpenPage) -> None:
    page = open_page("/?c=ZZZZZZZZZZ")
    expect(page.get_by_role("alert")).to_have_text("No circle has that code.")


def test_pages_are_accessible(open_page: OpenPage, scheme: str) -> None:
    page = open_page("/", color_scheme=scheme, viewport={"width": 390, "height": 844})
    assert_accessible(page)
    create_circle(page, "Accessible")
    assert_accessible(page)
    join(page, "Ana", 3)
    expect(page.get_by_text("Nobody else has joined yet")).to_be_visible()
    assert_accessible(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390


def test_responses_carry_security_headers(open_page: OpenPage) -> None:
    page = open_page("/")
    static = page.request.get("/")
    assert "default-src 'self'" in static.headers["content-security-policy"]
    assert page.request.get("/api/survey").headers["cache-control"] == "no-store"
