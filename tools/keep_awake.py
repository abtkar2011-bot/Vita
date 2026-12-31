"""Open فَطِن in a real browser so Streamlit Community Cloud counts a visit, and press
"Yes, get this app back up!" if the app went to sleep.

Streamlit Community Cloud puts an app to sleep after 12 hours without visitors, and a plain
HTTP request does not count as a visit, so this uses a headless Chromium.
Run every few hours by .github/workflows/keep-awake.yml. The site's link is in tools/app_url.txt.
"""
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

url = (os.environ.get("APP_URL") or Path(__file__).with_name("app_url.txt").read_text(encoding="utf-8")).strip()
if "PUT-THE-LINK-HERE" in url or not url.startswith(("https://", "http://")):
    print("Nothing to do yet: put the site's link (https://….streamlit.app) in tools/app_url.txt")
    sys.exit(0)

WAKE_BUTTON = re.compile(r"get this app back up", re.I)
APP_READY = '[data-testid="stApp"], [data-testid="stAppViewContainer"]'


def app_ready(page):
    """The app itself runs inside an iframe of the Streamlit Cloud page; look in every frame."""
    for frame in page.frames:
        try:
            if frame.locator(APP_READY).count():
                return True
        except Exception:
            pass
    return False


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 900}, locale="ar")
    page.goto(url, wait_until="domcontentloaded", timeout=120_000)
    woke = False
    deadline = time.time() + 300          # waking a sleeping app can take a minute or two
    while time.time() < deadline and not app_ready(page):
        button = page.get_by_role("button", name=WAKE_BUTTON)
        if button.count():
            print("The app was asleep, waking it up…")
            button.first.click()
            woke = True
        page.wait_for_timeout(5000)
    ok = app_ready(page)
    if ok:
        page.wait_for_timeout(15000)      # stay a little, like a real visitor
    page.screenshot(path="keep_awake.png")
    browser.close()

print(("✅ The site is awake" if ok else "❌ The site did not load") + (" (it was asleep and has been woken up)" if woke else ""))
sys.exit(0 if ok else 1)
