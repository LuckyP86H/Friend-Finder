"""Records docs/demo.gif against a running dev server.

npm run dev
uv run --with pillow python scripts/make_demo_gif.py http://localhost:8787
"""

import io
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import Page, sync_playwright

OUT = Path(__file__).parents[1] / "docs" / "demo.gif"


def answer(page: Page, answers: list[int]) -> None:
    for i, value in enumerate(answers):
        page.locator(f"input[name=q{i}][value='{value}']").check()


def join(page: Page, nickname: str, emoji: str, answers: list[int]) -> None:
    page.get_by_label("Nickname").fill(nickname)
    page.get_by_role("radio", name=emoji).check()
    answer(page, answers)
    page.get_by_role("button", name="See my matches").click()
    page.locator("#results-title").wait_for()


def main(url: str) -> None:
    frames: list[tuple[Image.Image, int]] = []

    def shot(page: Page, hold_ms: int) -> None:
        frames.append((Image.open(io.BytesIO(page.screenshot())).convert("RGB"), hold_ms))

    with sync_playwright() as p:
        path = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
        browser = p.chromium.launch(executable_path=path)

        def visitor(path: str) -> Page:
            context = browser.new_context(viewport={"width": 720, "height": 640}, base_url=url)
            page = context.new_page()
            page.goto(path)
            return page

        ana = visitor("/")
        ana.get_by_label("Name your circle").fill("Platform team")
        shot(ana, 1800)
        ana.get_by_role("button", name="Create circle").click()
        ana.get_by_role("heading", name="Join Platform team").wait_for()
        link = "/?" + ana.url.split("?", 1)[1]
        ana.get_by_label("Nickname").fill("Ana")
        ana.get_by_role("radio", name="🦊").check()
        shot(ana, 1800)
        answer(ana, [4, 5, 2, 3, 2, 5, 3, 1, 4, 5])
        ana.locator("#questions fieldset").nth(6).scroll_into_view_if_needed()
        shot(ana, 1500)
        ana.get_by_role("button", name="See my matches").click()
        ana.locator("#results-title").wait_for()

        join(visitor(link), "Bo", "🐢", [2, 2, 2, 1, 5, 3, 1, 1, 2, 2])
        join(visitor(link), "Cy", "🐙", [4, 4, 2, 4, 3, 5, 4, 1, 3, 5])
        join(visitor(link), "Dee", "🐼", [3, 2, 3, 2, 4, 3, 2, 2, 3, 2])

        ana.get_by_role("button", name="Refresh").click()
        ana.locator("#matches li").nth(2).wait_for()
        ana.evaluate("window.scrollTo(0, 0)")
        shot(ana, 3000)
        ana.locator("#matches summary").first.click()
        ana.locator("#matches li").first.evaluate("node => node.scrollIntoView()")
        shot(ana, 3500)
        ana.locator("#matches summary").first.click()
        ana.locator("#groups-block").scroll_into_view_if_needed()
        shot(ana, 3500)
        browser.close()

    OUT.parent.mkdir(exist_ok=True)
    images = [image.quantize(colors=128) for image, _ in frames]
    images[0].save(
        OUT,
        save_all=True,
        append_images=images[1:],
        duration=[hold for _, hold in frames],
        loop=0,
        optimize=True,
    )
    for i, (image, _) in enumerate(frames):
        if frame_dir := os.environ.get("FRAME_DIR"):
            image.save(Path(frame_dir) / f"{i}.png")
    print(f"{OUT} ({OUT.stat().st_size // 1024} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main(sys.argv[1])
