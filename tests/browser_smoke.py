"""Optional integration test. Requires Playwright, installed Chrome and the demo."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright


def check(browser, folder, width):
    page = browser.new_page(viewport={"width": width, "height": 840}, offline=True)
    page.set_default_timeout(10000)
    page.goto((folder / "demo.html").as_uri())
    page.locator("input[type=file]").set_input_files(str(folder / "demo.mp4"))
    page.locator("button[data-at='1.000']").first.click()
    page.wait_for_function("""() => {
        const v = document.querySelector('video');
        return !v.seeking && v.readyState >= 2 && Math.abs(v.currentTime - 1) < 0.05;
    }""")
    page.locator("[data-filter=error]").click()
    assert page.locator("ol li:visible").count() == 1
    page.locator("[data-filter=all]").click()
    page.locator("input[type=search]").fill("silence")
    assert page.locator("ol li:visible").count() == 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        for width in [390, 1280]:
            check(browser, Path(sys.argv[1]).resolve(), width)
        browser.close()
