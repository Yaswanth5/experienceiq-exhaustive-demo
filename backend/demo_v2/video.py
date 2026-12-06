"""Records the end-to-end demo walk-through with Playwright's built-in screen recording.

    python -m backend.demo_v2.video

The footage is a real browser session against the local site (release 1.0, as every ordinary
visitor gets it) and the local review dashboard, showing whatever result files exist when it is
recorded. Captions are overlaid on the page and say what is shown; nothing is staged or edited.
The recording does not submit any review decision. Playwright records WebM (VP8); no other
recording or encoding tool is installed or used.
"""

import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from backend.demo_v2 import dashboard
from backend.demo_v2.pipeline import SITE_DIR, VITE, _port_free, _stop, _wait_for, build_site
from backend.demo_v2.plan import DEMO_DIR

OUT = DEMO_DIR / "submission"
NAME = "ExperienceIQ_End_to_End_Demo"
SITE = "http://127.0.0.1:5174"
SIZE = {"width": 1280, "height": 720}

CAPTION = """(text) => {
  let box = document.getElementById('__demo_caption');
  if (!box) {
    box = document.createElement('div'); box.id = '__demo_caption';
    box.style.cssText = 'position:fixed;left:24px;right:24px;bottom:20px;z-index:2147483647;background:rgba(20,34,30,.92);' +
      'color:#fff;font:600 19px/1.4 Segoe UI,system-ui,sans-serif;padding:12px 18px;border-radius:8px;pointer-events:none';
    document.body.appendChild(box);
  }
  box.textContent = text;
}"""

CARD = """<!doctype html><meta charset=utf-8><body style="margin:0;height:100vh;display:grid;place-items:center;
background:#f6f3ec;font-family:Segoe UI,system-ui,sans-serif;color:#1d2a26"><div style="max-width:980px;padding:40px">
<h1 style="font-size:44px;color:#234b3f;margin:0 0 18px">%s</h1><div style="font-size:22px;line-height:1.5">%s</div></div></body>"""


class Walk:
    def __init__(self, page: Any) -> None:
        self.page = page

    def caption(self, text: str, seconds: float = 4.0) -> None:
        self.page.evaluate(CAPTION, text)
        self.page.wait_for_timeout(int(seconds * 1000))

    def card(self, title: str, body: str, seconds: float = 6.0) -> None:
        self.page.set_content(CARD % (title, body))
        self.page.wait_for_timeout(int(seconds * 1000))

    def go(self, url: str, text: str, seconds: float = 5.0, scroll: int = 0) -> None:
        self.page.goto(url, wait_until="load")
        self.caption(text, seconds)
        for _ in range(scroll):
            self.page.mouse.wheel(0, 420)
            self.page.wait_for_timeout(1600)


def record() -> Path:
    from playwright.sync_api import sync_playwright

    for port in (5174, 8765):
        if not _port_free(port):
            raise RuntimeError(f"port {port} is busy")
    build_site()
    site = subprocess.Popen(["node", str(VITE), "preview"], cwd=SITE_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    server = dashboard.serve(8765)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    board = "http://127.0.0.1:8765"
    raw = OUT / "video_raw"
    shutil.rmtree(raw, ignore_errors=True)
    try:
        _wait_for(f"{SITE}/home")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport=SIZE, record_video_dir=str(raw), record_video_size=SIZE)
            page = context.new_page()
            w = Walk(page)
            w.card("ExperienceIQ: end-to-end demo",
                   "From planted negative interactions to reviewed, testable improvements.<br><br>Fictional site, invented data, "
                   "synthetic visitors only. Everything runs locally on 127.0.0.1. Recorded with Playwright; captions describe what is shown.", 8)
            w.go(f"{SITE}/home", "Veridane Markets: the fictional site, release 1.0, exactly as every ordinary visitor gets it.", 5)
            page.get_by_label("Company name or ticker").fill("Zorvalune")
            page.get_by_role("button", name="Search").click()
            w.caption("Planted problem P4: release 1.0 finds the company only by its exact ticker, so a name search returns nothing.", 6)
            page.get_by_label("Company name or ticker").fill("ZVQ7")
            page.get_by_role("button", name="Search").click()
            w.caption("The ticker works. The tracker records only a fixed phrase code and the query length, never the typed words.", 6)
            w.go(f"{SITE}/financials", "Financials: statements are fetched; the CSV export (P6) fails silently when the server errors.", 6)
            w.card("How the evidence was produced",
                   "70 synthetic visits (31 desktop, 39 mobile) from a seeded plan: six planted problems, each with four matched normal "
                   "visits, six look-alikes and ten baseline visits. Each run uses a new local database.", 7)
            w.go(f"{board}/", "The review dashboard: every panel says where its data came from.", 6, scroll=1)
            w.go(f"{board}/inventory", "Website inventory, derived from the source code.", 4, scroll=1)
            w.go(f"{board}/coverage", "Negative-interaction catalogue: executed, designed, untestable, gaps and not applicable are reported separately.", 6, scroll=1)
            w.go(f"{board}/simulation", "Release 1.0 simulation: visits, devices and end reasons.", 5, scroll=1)
            w.go(f"{board}/evidence", "Evidence pack: data quality, rule hits and clusters (unchanged V1 analysis code).", 6, scroll=2)
            w.go(f"{board}/issues", "Four-agent analysis: issues, journeys and root-cause hypotheses, each cited to evidence. Hypotheses are never marked verified.", 8, scroll=3)
            w.go(f"{board}/recommendations", "Ranked recommendations with their factors. Every decision is left to a person: approve, reject or needs more evidence.", 8, scroll=2)
            w.go(f"{board}/review", "The decision log is hash-chained; an edited log is refused. This recording submits no decision.", 6)
            w.go(f"{board}/improvements", "Prepared changes stay off until a person approves them; then only a release 1.1 run switches them on.", 6)
            w.go(f"{board}/comparison", "Release 1.1 rerun with the same plan and seeds, compared visit by visit (shown when it exists).", 6, scroll=1)
            w.go(f"{board}/evaluation", "Offline evaluation against the hidden plan. The agents never see it.", 6, scroll=2)
            w.card("Limits", "Synthetic visitors and small samples: no claim about real people and no statistical significance. "
                   "Agent outputs were written in Claude Code sessions on a subscription login (no API key) and are replayed.", 8)
            video = page.video
            context.close()
            browser.close()
            source = Path(video.path())
    finally:
        _stop(site)
        server.shutdown()
        server.server_close()
    target = OUT / f"{NAME}.webm"
    target.unlink(missing_ok=True)
    source.replace(target)
    shutil.rmtree(raw, ignore_errors=True)
    return target


def main() -> int:
    started = time.monotonic()
    path = record()
    print(f"Wrote {path} ({path.stat().st_size // 1024} KiB) in {time.monotonic() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
