"""Screenshots pages at several widths in light and dark, for docs/design/.

Needs Playwright, which is a dev-only tool and not in requirements-dev.txt:

    venv/bin/pip install playwright && venv/bin/playwright install chromium
    venv/bin/python scripts/screenshots.py docs/design/after http://localhost:8000/ \
        http://localhost:8000/monitors/Checkout%20API

Files are named <page>-<width>-<theme>.png, where <page> comes from the URL path.
"""

import argparse
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import sync_playwright


def page_name(url: str) -> str:
    path = unquote(urlparse(url).path).strip("/")
    return "status" if not path else path.replace("/", "-").replace(" ", "-").lower()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--widths", default="390,1440,2560")
    parser.add_argument("--themes", default="light,dark")
    parser.add_argument("--browser", help="path to a Chromium binary, if not Playwright's own")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.browser)
        for theme in args.themes.split(","):
            for width in map(int, args.widths.split(",")):
                page = browser.new_page(
                    viewport={"width": width, "height": 900}, color_scheme=theme
                )
                for url in args.urls:
                    page.goto(url, wait_until="networkidle")
                    file = args.out / f"{page_name(url)}-{width}-{theme}.png"
                    page.screenshot(path=file, full_page=True)
                    print(file)
                page.close()
        browser.close()


if __name__ == "__main__":
    main()
