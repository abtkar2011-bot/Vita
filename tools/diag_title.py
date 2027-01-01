"""One-off check: how does the live login title «فَطِن» render in a Linux Chromium? Prints fonts info + a PNG (base64)."""
import base64, re, sys
from playwright.sync_api import sync_playwright
URL = "https://fatin-ai.streamlit.app"
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1280, "height": 900})
    pg.goto(URL, wait_until="domcontentloaded", timeout=120_000)
    frame = None
    for _ in range(80):
        for f in pg.frames:
            try:
                if f.locator(".vita-login-title").count():
                    frame = f; break
            except Exception:
                pass
        if frame: break
        btn = pg.get_by_role("button", name=re.compile("get this app back up", re.I))
        if btn.count(): btn.first.click()
        pg.wait_for_timeout(3000)
    if not frame:
        print("DIAG no title"); pg.screenshot(path="diag_full.png"); sys.exit(1)
    pg.wait_for_timeout(5000)
    info = frame.evaluate("""() => {
      const el = document.querySelector('.vita-login-title'); const cs = getComputedStyle(el);
      const fams = [...document.fonts].map(f => `${f.family}|${f.weight}|${f.status}|${(f.unicodeRange||'').slice(0,40)}`);
      return {family: cs.fontFamily, weight: cs.fontWeight, text: el.textContent,
              check800: document.fonts.check('800 40px Tajawal', 'فَطِن'), check400: document.fonts.check('400 40px Tajawal', 'فَطِن'),
              fonts: fams.slice(0, 40)};
    }""")
    for k, v in info.items(): print("DIAG", k, v)
    for name, loc in [("brand", frame.locator(".vita-login-brand"))]:
        data = base64.b64encode(loc.screenshot()).decode()
        print(f"PNG_{name}_START")
        for i in range(0, len(data), 800): print("B64:" + data[i:i + 800])
        print(f"PNG_{name}_END")
    b.close()
