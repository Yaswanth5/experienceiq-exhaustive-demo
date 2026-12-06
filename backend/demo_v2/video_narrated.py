"""Records the narrated submission video: real screen footage, a Windows voice, and an MP4.

    python -m backend.demo_v2.video_narrated

1. Each scene's narration is spoken to a WAV by a voice built into Windows (scripts/narration_tts.ps1;
   local, no service, no cost) and its length is measured.
2. A real headless Chromium session records the local site (release 1.0, as every ordinary visitor
   gets it) and a private copy of the review dashboard on port 8766 (a dashboard already running on
   8765 is left alone). Each scene stays on screen exactly as long as its narration; the start of
   each scene is measured from the start of the recording.
3. The narration WAVs are placed at those measured times in one track, and Windows' built-in media
   composition (scripts/narration_mux.ps1) renders an MP4 with H.264 video and AAC audio.
4. The MP4 is read back: duration, tracks, the audio extracted again and measured scene by scene.

The narration describes what the result files say when it is recorded; the human-review sentence is
built from the actual decision log. The recording submits no decision. The original silent WebM is
not touched.
"""

from __future__ import annotations

import array
import json
import math
import shutil
import subprocess
import sys
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT
from backend.demo_v2 import dashboard, review
from backend.demo_v2.pipeline import SITE_DIR, VITE, _port_free, _stop, _wait_for, build_site
from backend.demo_v2.plan import DEMO_DIR

OUT = DEMO_DIR / "submission"
NAME = "ExperienceIQ_End_to_End_Demo_Narrated"
WORK = PROJECT_ROOT / "output" / "demo_v2" / "narration"
SITE = "http://127.0.0.1:5174"
PORT = 8766
BOARD = f"http://127.0.0.1:{PORT}"
SIZE = {"width": 1280, "height": 720}
VOICE = "Microsoft Mark"
RATE = "-4%"
PAD = 0.9  # seconds of picture after each narration line
SCRIPTS = PROJECT_ROOT / "scripts"

OVERLAY = """([title, caption]) => {
  const old = document.getElementById('__v_title'); if (old) old.remove();
  const oldc = document.getElementById('__v_caption'); if (oldc) oldc.remove();
  const fade = document.createElement('div');
  fade.style.cssText = 'position:fixed;inset:0;background:#14221e;z-index:2147483646;opacity:1;transition:opacity .55s ease;pointer-events:none';
  document.body.appendChild(fade); requestAnimationFrame(() => requestAnimationFrame(() => { fade.style.opacity = '0'; }));
  setTimeout(() => fade.remove(), 800);
  const t = document.createElement('div'); t.id = '__v_title';
  t.style.cssText = 'position:fixed;top:16px;right:20px;z-index:2147483647;background:#d08a3a;color:#fff;' +
    'font:700 17px/1.3 Segoe UI,system-ui,sans-serif;padding:7px 14px;border-radius:6px;pointer-events:none;box-shadow:0 2px 8px rgba(0,0,0,.25)';
  t.textContent = title; document.body.appendChild(t);
  if (caption) {
    const c = document.createElement('div'); c.id = '__v_caption';
    c.style.cssText = 'position:fixed;left:24px;right:24px;bottom:18px;z-index:2147483647;background:rgba(20,34,30,.9);color:#fff;' +
      'font:600 18px/1.4 Segoe UI,system-ui,sans-serif;padding:10px 16px;border-radius:8px;pointer-events:none';
    c.textContent = caption; document.body.appendChild(c);
  }
}"""

CARD = """<!doctype html><meta charset=utf-8><body style="margin:0;height:100vh;display:grid;place-items:center;
background:linear-gradient(135deg,#f6f3ec 0%%,#ece6d8 100%%);font-family:Segoe UI,system-ui,sans-serif;color:#1d2a26">
<div style="max-width:1000px;padding:40px 56px;border-left:8px solid #234b3f"><div style="font-size:18px;letter-spacing:.12em;
text-transform:uppercase;color:#b4510d;font-weight:700;margin-bottom:10px">%s</div><h1 style="font-size:46px;line-height:1.15;color:#234b3f;
margin:0 0 22px">%s</h1><div style="font-size:23px;line-height:1.55">%s</div></div></body>"""


@dataclass
class Scene:
    id: str
    title: str
    caption: str
    narration: str
    show: Callable[[Any], None]
    during: Callable[[Any, float], None] = lambda page, seconds: page.wait_for_timeout(int(seconds * 1000))
    start: float = 0.0
    seconds: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)


def _card(kicker: str, title: str, body: str) -> Callable[[Any], None]:
    return lambda page: page.set_content(CARD % (kicker, title, body))


def _go(url: str) -> Callable[[Any], None]:
    def show(page: Any) -> None:
        page.goto(url, wait_until="load")
        page.wait_for_timeout(300)

    return show


def _scroll(steps: int, pixels: int = 360) -> Callable[[Any, float], None]:
    """Hold the scene, scrolling gently a few times while it is spoken."""

    def during(page: Any, seconds: float) -> None:
        gap = seconds / (steps + 1)
        for _ in range(steps):
            page.wait_for_timeout(int(gap * 1000))
            page.mouse.wheel(0, pixels)
        page.wait_for_timeout(int(gap * 1000))

    return during


def _search(word: str) -> Callable[[Any], None]:
    def show(page: Any) -> None:
        if "/home" not in page.url:
            page.goto(f"{SITE}/home", wait_until="load")
        box = page.get_by_label("Company name or ticker")
        box.scroll_into_view_if_needed()
        box.fill("")
        box.type(word, delay=70)
        page.get_by_role("button", name="Search").click()
        page.wait_for_timeout(500)

    return show


def _first_form(page: Any) -> None:
    page.goto(f"{BOARD}/recommendations", wait_until="load")
    page.locator("form.decide").first.scroll_into_view_if_needed()
    page.mouse.wheel(0, 200)
    page.wait_for_timeout(300)


def review_sentence() -> str:
    entries = review.read_log()
    if not entries:
        return "At the time of this recording, no decision has been recorded: the human review is pending."
    decided = len(review.latest_decisions(entries))
    return (f"At the time of this recording, decisions on {decided} of the thirteen recommendations had been recorded; "
            "the review is not yet complete, and no release has been changed.")  # fmt: skip


def scenes() -> list[Scene]:
    flow = json.loads(review.WORKFLOW.read_text(encoding="utf-8"))
    statuses = [p["recommendation"]["hypothesis_status"] for r in flow["issues"] for p in r["recommendations"]]
    count = {s: statuses.count(s) for s in ("supported", "hypothesis", "inconclusive", "weakened")}
    words = {2: "two", 3: "three", 4: "four", 5: "five", 13: "thirteen"}
    w = lambda n: words.get(n, str(n))  # noqa: E731
    if len(statuses) != 13 or len(flow["issues"]) != 5:
        raise RuntimeError("the narration expects the replayed result with 5 issues and 13 recommendations")
    return [
        Scene("01_intro", "ExperienceIQ", "",
              "This is ExperienceIQ: an educational demonstration of how a team can find the moments where a website lets its "
              "visitors down, and turn that evidence into improvements that people review before anything changes. Everything you "
              "will see runs locally, on a fictional website, with synthetic visitors only.",
              _card("Demonstration", "From negative interactions to reviewed improvements",
                    "A fictional website, invented company data and synthetic visitors.<br>Everything runs locally on 127.0.0.1.")),
        Scene("02_problem", "The problem", "",
              "Ignored clicks, slow pages, searches that find nothing, choices that disappear, and silent failures all cost "
              "visitors time and trust, yet they rarely stand out in ordinary analytics. The objective is a complete and honest "
              "loop: observe these moments with privacy-safe events, analyse them with evidence-bound agents, and keep every "
              "decision with a person.",
              _card("Problem and objective", "Negative interactions are costly and hard to see",
                    "Observe with privacy-safe events &rarr; analyse with evidence-bound agents &rarr; a person decides &rarr; "
                    "test approved changes with an equivalent rerun.")),
        Scene("03_site", "Veridane Markets", "Fictional site, release 1.0: what every ordinary visitor gets",
              "This is Veridane Markets, the fictional demonstration website, with an invented company called Zorvalune Works. "
              "It is shown here as release one point zero, exactly as every ordinary visitor gets it.",
              _go(f"{SITE}/home")),
        Scene("04_search_name", "Planted problem: name search", "Searching by company name finds nothing in release 1.0",
              "Six problems were planted on purpose. Here is one of them: searching for the company by its name finds nothing, "
              "because release one point zero only matches the exact ticker.",
              _search("Zorvalune")),
        Scene("05_search_ticker", "Privacy by design", "Only a fixed phrase code and the query length are recorded",
              "The ticker works. Notice what the tracker keeps: only a fixed phrase code and the length of the query. The words a "
              "visitor types are never recorded.",
              _search("ZVQ7")),
        Scene("06_financials", "The financials page", "Statements are fetched; more planted problems live here",
              "On the financials page, the statements are fetched from the server. Other planted problems live here: slow "
              "statements with no loading feedback, an ignored first click on a tab, choices lost after visiting another page, "
              "and a CSV export that fails silently. A sixth, a notice that covers the main button on phones, is on the home page.",
              _go(f"{SITE}/financials"), _scroll(1, 300)),
        Scene("07_visitors", "Synthetic visitors", "",
              "Seventy synthetic visitors were run in a real browser from one seeded plan: thirty-one on desktop and thirty-nine "
              "on mobile. Each planted problem has four problem visits, each matched with a normal visit that has the same device, "
              "persona and seed. Six look-alike behaviours and ten baseline visits check that normal behaviour is not flagged. The "
              "visitors react only to what the page shows.",
              _card("How the evidence was produced", "70 synthetic visits from one seeded plan",
                    "31 desktop &middot; 39 mobile<br>6 planted problems &times; 4 matched pairs<br>6 look-alikes &middot; 10 baseline "
                    "visits<br>A new local database for every run")),
        Scene("08_dashboard", "The review dashboard", "Every panel says where its data came from",
              "Everything comes together in the local review dashboard. The lifecycle at the top shows each stage, and every "
              "panel carries a badge that says where its data came from: the source code, the simulation, the agents, code, or a "
              "human decision.",
              _go(f"{BOARD}/"), _scroll(1, 380)),
        Scene("09_coverage", "Coverage, measured honestly", "40 classes assessed; only executed classes count as covered",
              "Thirty-two interactions were inventoried from the source code, and forty classes of negative interaction were "
              "assessed. Eighteen were executed in the simulation. The rest are reported as designed only, untestable, known gaps, "
              "or not applicable, rather than counted as covered.",
              _go(f"{BOARD}/coverage"), _scroll(2, 380)),
        Scene("10_evidence", "From events to evidence", "Rules S01 to S12 applied to every session; hits grouped into clusters",
              "The tracker's events become an evidence pack. Twelve deterministic rules, such as repeated clicks, a click with no "
              "response, or an empty search, are applied to every session, and their hits are grouped into clusters by page and "
              "rule. In release one point zero, every planted problem fired its expected rule in all four problem visits, and no "
              "matched normal visit did.",
              _go(f"{BOARD}/evidence"), _scroll(3, 380)),
        Scene("11_agents", "Four agents", "Detection, journeys, root causes, recommendations: evidence pack only",
              "Four specialist agents analysed only this evidence pack. They never saw the plan or the answer key. The detection "
              f"agent grouped the clusters into {w(len(flow['issues']))} issues. The journey agent reconstructed each struggling "
              "visit, step by step. The root-cause agent proposed hypotheses, with supporting and opposing evidence. An automatic "
              "validator checked every output, and earlier attempts that broke its rules are kept, not hidden.",
              _go(f"{BOARD}/issues"), _scroll(4, 420)),
        Scene("12_recommendations", "13 recommendations", "Ranked by a transparent score; every hypothesis status shown",
              f"The recommendation agent proposed {w(len(statuses))} changes. They are ranked by a transparent score, and each "
              f"shows the hypothesis it depends on. {w(count['supported']).capitalize()} rest on supported hypotheses, "
              f"{w(count['hypothesis'])} on untested hypotheses, {w(count['inconclusive'])} are inconclusive, and "
              f"{w(count['weakened'])} are weakened by the evidence. Supported never means proven: no hypothesis is marked as verified.",
              _go(f"{BOARD}/recommendations"), _scroll(3, 420)),
        Scene("13_gate", "The human approval gate", "Approve, reject or needs more evidence; a reason is required",
              "Nothing changes without a person. For each recommendation, the reviewer chooses approve, reject, or needs more "
              "evidence, and must give a reason. An approval must name one prepared change explicitly. Every decision is appended "
              "to a hash-chained log, so any edit is detected. " + review_sentence(),
              _first_form),
        Scene("14_improvements", "Controlled improvement", "Prepared changes stay off until a person approves them",
              "Four candidate changes are prepared in the code, but all of them are switched off. Only a change a person approves "
              "can be switched on, and only in a release one point one rerun with the same plan and seeds. That rerun, and its "
              "before and after comparison, have not been run: they wait for the human review.",
              _go(f"{BOARD}/improvements")),
        Scene("15_result", "The actual result", "5 of 6 planted problems found; P2 missed and disclosed",
              "Offline, the agents' issues were compared with the hidden plan. Five of the six planted problems were found, with no "
              "false issue. The ignored first click, problem P two, was missed: its signals share a cluster with a harmless "
              "re-click look-alike, and the detection agent dismissed that cluster as ordinary tab use. This limitation is "
              "reported as it is.",
              _go(f"{BOARD}/evaluation"), _scroll(3, 380)),
        Scene("16_close", "Limits and next steps", "",
              "These are synthetic visitors and small samples, so nothing here is a claim about real people, and no statistical "
              "significance is claimed. The agent outputs were written in Claude Code sessions and are replayed, not generated "
              "live. Next come the human review, and then the release one point one rerun of the approved changes. Thank you for "
              "watching.",
              _card("Limits and next steps", "Honest results, human decisions",
                    "Synthetic visitors, small samples: no claim about real people.<br>Agent outputs: Claude Code sessions, "
                    "validated and replayed.<br>Next: human review &rarr; release 1.1 rerun of approved changes only.")),
    ]  # fmt: skip


def ssml(text: str) -> str:
    body = text.replace("&", "and").replace("<", "").replace(">", "")
    body = body.replace(". ", ". <break time='280ms'/>").replace(": ", ": <break time='180ms'/>")
    return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
            f"<prosody rate='{RATE}'>{body}</prosody></speak>")  # fmt: skip


def _powershell(script: str, *arguments: str) -> str:
    done = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / script), *arguments],
                          capture_output=True, text=True, check=False)  # fmt: skip
    if done.returncode != 0:
        raise RuntimeError(f"{script} failed: {(done.stdout + done.stderr)[-800:]}")
    return done.stdout


def _read(path: Path) -> tuple[array.array[int], int]:
    with wave.open(str(path)) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise RuntimeError(f"{path}: expected 16-bit mono speech")
        return array.array("h", w.readframes(w.getnframes())), w.getframerate()


def _trim(samples: array.array[int], rate: int, threshold: int = 300) -> array.array[int]:
    loud = [i for i in range(0, len(samples), rate // 100) if abs(samples[i]) > threshold]
    if not loud:
        return samples
    start, end = max(0, loud[0] - rate // 20), min(len(samples), loud[-1] + rate // 5)
    return samples[start:end]


def synthesize(all_scenes: list[Scene]) -> dict[str, tuple[array.array[int], int]]:
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True)
    lines = [{"id": s.id, "ssml": ssml(s.narration)} for s in all_scenes]
    (WORK / "lines.json").write_text(json.dumps(lines), encoding="utf-8")
    _powershell("narration_tts.ps1", "-InputJson", str(WORK / "lines.json"), "-OutDir", str(WORK), "-Voice", VOICE)
    speech = {}
    for s in all_scenes:
        samples, rate = _read(WORK / f"{s.id}.wav")
        speech[s.id] = (_trim(samples, rate), rate)
        s.seconds = len(speech[s.id][0]) / rate + PAD
    return speech


def record(all_scenes: list[Scene]) -> tuple[Path, float]:
    from playwright.sync_api import sync_playwright

    for port in (5174, PORT):
        if not _port_free(port):
            raise RuntimeError(f"port {port} is busy")
    build_site()
    site = subprocess.Popen(["node", str(VITE), "preview"], cwd=SITE_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    server = dashboard.serve(PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    raw = WORK / "video_raw"
    try:
        _wait_for(f"{SITE}/home")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(viewport=SIZE, record_video_dir=str(raw), record_video_size=SIZE)
            page = context.new_page()
            t0 = time.monotonic()  # the recording starts with the page
            for s in all_scenes:
                s.show(page)
                page.evaluate(OVERLAY, [s.title, s.caption])
                s.start = time.monotonic() - t0
                s.during(page, s.seconds)
            page.wait_for_timeout(1200)
            total = time.monotonic() - t0
            video = page.video
            context.close()
            browser.close()
            source = Path(video.path())
    finally:
        _stop(site)
        server.shutdown()
        server.server_close()
    return source, total


def build_track(all_scenes: list[Scene], speech: dict[str, tuple[array.array[int], int]], seconds: float, path: Path) -> None:
    rate = next(iter(speech.values()))[1]
    track = array.array("h", bytes(2 * int(seconds * rate)))
    for s in all_scenes:
        samples, _ = speech[s.id]
        at = int((s.start + 0.25) * rate)  # just after the fade-in
        end = min(len(track), at + len(samples))
        track[at:end] = samples[:end - at]
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(track.tobytes())


def verify(mp4: Path, all_scenes: list[Scene]) -> dict[str, Any]:
    info = _powershell("narration_mux.ps1", "-Check", str(mp4), "-AudioOut", str(WORK / "readback.wav"))
    with wave.open(str(WORK / "readback.wav")) as w:
        rate, channels = w.getframerate(), w.getnchannels()
        data = array.array("h", w.readframes(w.getnframes()))
        duration = w.getnframes() / rate

    def rms(a: float, b: float) -> float:
        seg = data[int(a * rate) * channels:int(b * rate) * channels]
        return math.sqrt(sum(x * x for x in seg) / len(seg)) if seg else 0.0

    per_scene = []
    for s in all_scenes:
        speech_end = s.start + s.seconds - PAD + 0.25
        per_scene.append({"scene": s.id, "start_s": round(s.start, 2), "end_s": round(s.start + s.seconds, 2),
                          "speech_rms": round(rms(s.start + 0.4, speech_end - 0.2)),
                          "gap_rms_after": round(rms(speech_end + 0.15, s.start + s.seconds))})  # fmt: skip
    return {"readback": info.strip().splitlines(), "audio_seconds": round(duration, 2), "scenes": per_scene,
            "all_scenes_have_speech": all(x["speech_rms"] > 500 for x in per_scene)}  # fmt: skip


def main() -> int:
    started = time.monotonic()
    before = review.read_log()
    all_scenes = scenes()
    speech = synthesize(all_scenes)
    source, total = record(all_scenes)
    if review.read_log() != before:
        print("Note: the decision log changed during the recording; the review sentence describes the log at the start.")
    (WORK / "timeline.json").write_text(json.dumps(
        {"voice": VOICE, "rate": RATE, "recorded_seconds": round(total, 2),
         "scenes": [{"id": s.id, "title": s.title, "caption": s.caption, "start_s": round(s.start, 2),
                     "seconds": round(s.seconds, 2), "narration": s.narration} for s in all_scenes]}, indent=2), encoding="utf-8")  # fmt: skip
    track = WORK / "narration.wav"
    build_track(all_scenes, speech, total, track)
    target = OUT / f"{NAME}.mp4"
    print(_powershell("narration_mux.ps1", "-Video", str(source), "-Audio", str(track), "-Out", str(target), "-VideoBitrate", "1600000").strip())
    result = verify(target, all_scenes)
    timeline = json.loads((WORK / "timeline.json").read_text(encoding="utf-8"))
    (WORK / "timeline.json").write_text(json.dumps(timeline | {"mp4": str(target), "verification": result}, indent=2), encoding="utf-8")
    for s in all_scenes:
        frame = WORK / f"frame_{s.id}.jpg"
        _powershell("narration_mux.ps1", "-FrameOf", str(target), "-At", f"{s.start + s.seconds / 2:.2f}", "-FrameOut", str(frame))
    print(json.dumps(result, indent=2))
    print(f"Wrote {target} ({target.stat().st_size // 1024} KiB) in {time.monotonic() - started:.0f} s")
    return 0 if result["all_scenes_have_speech"] else 1


if __name__ == "__main__":
    sys.exit(main())
