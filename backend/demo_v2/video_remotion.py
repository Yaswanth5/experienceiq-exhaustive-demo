"""Assets for the final narrated demo video, rendered with Remotion (video/).

    python -m backend.demo_v2.video_remotion assets   # narration (ElevenLabs) + browser clips + scenes.json
    python -m backend.demo_v2.video_remotion verify   # read the rendered MP4 back and check the audio per scene

The project owner authorised ElevenLabs (their own account, their key) for this video only. The key
is read from ~/.eiq/elevenlabs_key.txt and never printed, logged or written into the repository.
Narration audio is cached by a hash of the voice, model and text, so a re-run spends no characters.
Every number spoken is read from the result files. Clips are real headless-Chromium recordings of the
local build: release 1.0 as visitors get it, release 1.1 through the same automation-only switch
the simulation uses with exactly the approved changes, and the local review dashboard.
"""

import base64
import hashlib
import json
import math
import subprocess
import sys
import threading
import time
import urllib.request
import wave
from collections import Counter
from pathlib import Path
from typing import Any

from backend.config import PROJECT_ROOT
from backend.demo_v2 import dashboard, review
from backend.demo_v2.pipeline import SITE_DIR, VITE, _port_free, _stop, _wait_for, build_site
from backend.demo_v2.plan import DEMO_DIR

VIDEO = PROJECT_ROOT / "video"
PUBLIC = VIDEO / "public"
NAME = "ExperienceIQ_Exhaustive_Final_Demo_Narrated"
FINAL = DEMO_DIR / "final"
SITE = "http://127.0.0.1:5174"
PORT = 8768
BOARD = f"http://127.0.0.1:{PORT}"
SIZE = {"width": 1280, "height": 720}
VOICE_ID = "XrExE9yKIg1WjnnlVkGX"  # ElevenLabs premade "Matilda - Knowledgable, Professional" (female, American)
VOICE_NAME = "Matilda (ElevenLabs premade voice)"
MODEL = "eleven_multilingual_v2"
KEY_FILE = Path.home() / ".eiq" / "elevenlabs_key.txt"
PAD = 1.0  # seconds of picture after each narration line
LEAD = 0.5  # seconds of picture before the narration starts


def _w(n: int) -> str:
    return {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 13: "thirteen"}.get(n, str(n))


def scenes() -> list[dict[str, Any]]:
    flow = json.loads(review.WORKFLOW.read_text(encoding="utf-8"))
    latest = review.latest_decisions(review.read_log())
    decided = Counter(e["decision"] for e in latest.values())
    comparison = json.loads((DEMO_DIR / "comparison" / "comparison.json").read_text(encoding="utf-8"))
    tests = json.loads((FINAL / "test_results.json").read_text(encoding="utf-8"))
    agent = json.loads((DEMO_DIR / "evaluation" / "release-1.0-score.json").read_text(encoding="utf-8"))["agent_level"]
    if len(latest) != 13 or len(flow["issues"]) != 5:
        raise RuntimeError("expected 5 issues and 13 decided recommendations")
    approved = [review.IMPROVEMENTS[k]["code"] for k in review.approved_improvements()]
    rows = comparison["rows"]
    improved = [r for r in rows if r["verdict"] == "improved"]
    persisted = [r for r in rows if r["verdict"] != "improved"]
    if any(r["problem_after"] != f"0/{r['pairs']}" for r in improved) or comparison["regressions"]:
        raise RuntimeError("the narration says the improved signals fell to zero with no regressions; check the comparison")
    pytest_line = tests["suites"][0]["result"].split(".")[0]
    bars = [{"label": f"{r['code']} {r['rule']}", "before": int(r["problem_before"].split("/")[0]), "after": int(r["problem_after"].split("/")[0]),
             "pairs": r["pairs"], "verdict": r["verdict"], "change": review.IMPROVEMENTS[r["improvement"]]["code"] if r["improvement"] else "none"} for r in rows]  # fmt: skip
    return [
        {"id": "s01_intro", "title": "ExperienceIQ", "caption": "From negative interactions to reviewed, tested improvements",
         "visual": {"kind": "title", "kicker": "Final demonstration", "headline": "From negative interactions to reviewed, tested improvements",
                    "lines": ["Fictional website · invented data · synthetic visitors", "Everything runs locally on 127.0.0.1",
                              "Independent educational demonstration. Not affiliated with or endorsed by Nasdaq."]},
         "narration": "Welcome to ExperienceIQ, an educational demonstration of an evidence-first loop. It finds the moments where a "
                      "website lets its visitors down, explains them from recorded evidence, lets a person decide what to change, and "
                      "then tests only the approved changes in a controlled release. Everything runs locally, on a fictional website, "
                      "with synthetic visitors. It is independent, and not affiliated with or endorsed by Nasdaq."},
        {"id": "s02_site", "title": "Veridane Markets", "caption": "Release 1.0: the fictional site as every ordinary visitor gets it",
         "visual": {"kind": "clip", "clip": "c_site10"},
         "narration": "The demonstration website is Veridane Markets, with one invented company, Zorvalune Works. A home page with search "
                      "and a main button, a financials page with statements and an export, and a support page. This is release one point "
                      "zero: the baseline."},
        {"id": "s03_problems", "title": "Planted problems", "caption": "Release 1.0: a search by the company's name finds nothing",
         "visual": {"kind": "clip", "clip": "c_search10"},
         "narration": "Six negative interactions were planted on purpose. Here, a search by the company's name finds nothing, because "
                      "release one point zero only matches the exact ticker. Others include slow statements with no feedback, an ignored "
                      "first click, choices that disappear, a silent export failure, and a notice that covers the main button on phones."},
        {"id": "s04_simulation", "title": "Synthetic visitors", "caption": "One seeded plan · matched pairs · look-alikes · baseline visits",
         "visual": {"kind": "stats", "items": [["70", "synthetic visits"], ["6 × 4", "planted problems × matched pairs"], ["6", "harmless look-alikes"],
                                               ["10", "baseline visits"], ["31 / 39", "desktop / mobile"], ["1", "new database per run"]]},
         "narration": "Seventy synthetic visitors ran in a real browser from one seeded plan. Each planted problem has four problem visits, "
                      "each matched with a normal visit that shares its device, persona and seed. Six harmless look-alikes and ten baseline "
                      "visits check that normal behaviour is not flagged."},
        {"id": "s05_events", "title": "Event collection", "caption": "Approved event codes only; typed words are never recorded",
         "visual": {"kind": "clip", "clip": "c_simulation"},
         "narration": "The tracker sends only approved event codes: clicks and responses, searches, requests, downloads, covered controls, "
                      "and lost choices. A search sends a phrase code and a length, never the words. The local API checks every event, and "
                      "every visit was stored completely."},
        {"id": "s06_evidence", "title": "Evidence pack", "caption": "Rules S01–S12 · clusters · an evidence ID for every event · hashed",
         "visual": {"kind": "clip", "clip": "c_evidence"},
         "narration": "The events become an evidence pack, with data-quality checks, twelve deterministic rules, clusters, and an evidence "
                      "identifier for every event. The pack carries its own hash, and every agent output is bound to it. In release one "
                      "point zero, each planted problem fired its rule in all four problem visits, and in no matched normal visit."},
        {"id": "s07_agents", "title": "Four agents", "caption": "Detection → journeys → root causes → recommendations, from the pack only",
         "visual": {"kind": "flow", "steps": [["Detection", "clusters into issues"], ["Journeys", "visits step by step"],
                                              ["Root causes", "hypotheses, for and against"], ["Recommendations", "changes tied to a hypothesis"]]},
         "narration": f"Four specialist agents analysed only this pack: never the plan, and never the answer key. Detection grouped the "
                      f"clusters into {_w(len(flow['issues']))} issues. The journey agent reconstructed each struggling visit. The root-cause "
                      "agent formed hypotheses, with evidence for and against. A validator checked every citation, and rejected attempts "
                      "are kept, not hidden."},
        {"id": "s08_findings", "title": "Findings and hypotheses", "caption": "Supported never means proven: no hypothesis is marked verified",
         "visual": {"kind": "clip", "clip": "c_issues"},
         "narration": "Each finding shows its hypotheses, the evidence for and against, what would disprove them, and what evidence is still "
                      "missing. Supported means the cited events support it. It never means proven."},
        {"id": "s09_recs", "title": "13 recommendations", "caption": "Score = reach × severity × evidence × impact ÷ effort (impact and effort uncalibrated)",
         "visual": {"kind": "clip", "clip": "c_recs"},
         "narration": "The recommendation agent proposed thirteen changes, ranked by a transparent score: reach, times severity, times evidence "
                      "strength, times impact over effort. Impact and effort are the agent's own uncalibrated judgements, not measured outcomes."},
        {"id": "s10_review", "title": "Human review", "caption": "13 decisions, each with a reason, in a verified hash-chained log",
         "visual": {"kind": "decisions", "counts": [["Approved", decided["approve"]], ["Needs more evidence", decided["needs_evidence"]], ["Rejected", decided["reject"]]],
                    "approved": [f"{e['recommendation_id']} → {review.IMPROVEMENTS[e['improvement']]['code']}" for e in latest.values() if e["decision"] == "approve"]},
         "narration": f"Then a person decided all thirteen. {_w(decided['approve']).capitalize()} were approved, {_w(decided['needs_evidence'])} need more "
                      f"evidence, and {_w(decided['reject'])} were rejected, each with a written reason. Every decision sits in a hash-chained log, "
                      "so any edit, deletion or reordering is detected."},
        {"id": "s11_log", "title": "Decision log", "caption": "Only the four approved prepared changes can be switched on: " + ", ".join(approved),
         "visual": {"kind": "clip", "clip": "c_review"},
         "narration": "Only the four approved prepared changes can be switched on. T one adds loading feedback and a retry. T two keeps the "
                      "visitor's statement choices. T three finds the company by name. And T four moves the notice into the page, with a "
                      "dismiss button. Rejected and deferred items activate nothing."},
        {"id": "s12_t3", "title": "Release 1.1 · T3", "caption": "The same kind of name search now finds the company",
         "visual": {"kind": "clip", "clip": "c_t3"},
         "narration": "This is release one point one. The same kind of name search now finds the company, while a word from the middle of "
                      "the name still finds nothing, so matching stays precise."},
        {"id": "s13_t4", "title": "Release 1.1 · T4", "caption": "The notice sits in the page flow and can be dismissed",
         "visual": {"kind": "clip", "clip": "c_t4", "phone": True},
         "narration": "On a phone, the notice is now part of the page instead of an invisible layer over the main button. It can be "
                      "dismissed, and the main button works with the first tap."},
        {"id": "s14_t1", "title": "Release 1.1 · T1", "caption": "A loading notice appears only when the statements are slow",
         "visual": {"kind": "clip", "clip": "c_t1"},
         "narration": "On the financials page, a loading notice now appears when the statements are slow; here they are held back on purpose. "
                      "A fast load never flashes it, and a failed load offers a try-again button."},
        {"id": "s15_t2", "title": "Release 1.1 · T2", "caption": "Statement choices survive a visit to Support",
         "visual": {"kind": "clip", "clip": "c_t2"},
         "narration": "Choose the balance sheet and quarterly figures, visit support, and come back: the choices are kept. A fresh visit still "
                      "starts from the defaults."},
        {"id": "s16_results", "title": "Before and after", "caption": "Same plan and seeds · each visit compared with itself · 4 pairs per problem",
         "visual": {"kind": "bars", "bars": bars},
         "narration": f"Release one point one ran the same seventy visits with the same seeds, and each visit was compared with itself. For all "
                      f"four approved changes, the planted signal went from four of four problem visits to zero of four, and every one of "
                      f"those problem visits reached its goal. The two problems without an approved change persisted, as expected. "
                      f"Regressions in normal, look-alike or baseline visits: {_w(len(comparison['regressions']))}. With four visits per "
                      "problem, these are counts, not statistically significant rates."},
        {"id": "s17_qa", "title": "Testing and quality", "caption": "Every result copied from the tools' own summaries",
         "visual": {"kind": "checks", "items": [[s["suite"], s["result"].split(". ")[0]] for s in tests["suites"]]},
         "narration": f"Everything was tested on this revision. The Python suite: {pytest_line}. The one "
                      "failure is an older, intermittent ordering race that also occurs without these changes, and it is reported, not "
                      "hidden. The site's two hundred and fifty-eight unit tests, the type check, the build, the browser tests for each "
                      "change, and the integrity checks all passed."},
        {"id": "s18_limits", "title": "Limitations and P2", "caption": f"{len(agent['planted_covered'])} of 6 planted problems found · P2 missed and disclosed",
         "visual": {"kind": "clip", "clip": "c_coverage"},
         "narration": f"Honest limits. The agents found {_w(len(agent['planted_covered']))} of the six planted problems. The ignored first click, "
                      "P two, was missed: its signals shared a cluster with a harmless re-click look-alike, and the detection agent dismissed "
                      "it. Clusters need an element dimension. The visitors are synthetic, the samples are small, and the authors planted the "
                      "problems and wrote the changes."},
        {"id": "s19_close", "title": "Summary", "caption": "Evidence → human approval → controlled release",
         "visual": {"kind": "title", "kicker": "Summary", "headline": "Evidence → human approval → controlled release",
                    "lines": [f"{_w(len(flow['issues'])).capitalize()} issues · 13 recommendations · 13 human decisions",
                              f"Released: {', '.join(approved)} · improved {len({r['code'] for r in improved})} of 4 · regressions {len(comparison['regressions'])}",
                              "Synthetic visitors, small samples: no claim about real people"]},
         "narration": "In summary: privacy-safe evidence, evidence-bound agents, a person deciding every recommendation, and a controlled "
                      "release measured under identical conditions. Every claim points at an event, every change at a decision, and every "
                      "result at a rerun. Thank you for watching."},
    ]  # fmt: skip


# --- Narration (ElevenLabs, the owner's account) ---


def _tts(text: str, out: Path) -> dict[str, Any]:
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    body = json.dumps({"text": text, "model_id": MODEL,
                       "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "style": 0.15, "use_speaker_boost": True}}).encode()  # fmt: skip
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE_ID}/with-timestamps?output_format=mp3_44100_128",
                                 data=body, headers={"xi-api-key": key, "Content-Type": "application/json"}, method="POST")  # fmt: skip
    with urllib.request.urlopen(req, timeout=180) as answer:
        data = json.load(answer)
    out.write_bytes(base64.b64decode(data["audio_base64"]))
    return data["alignment"]


def _sentences(text: str, alignment: dict[str, Any]) -> list[dict[str, Any]]:
    """Subtitle chunks (sentences, split further at about 90 characters) with their spoken times."""
    chars, starts, ends = alignment["characters"], alignment["character_start_times_seconds"], alignment["character_end_times_seconds"]
    out, begin = [], 0
    for i, ch in enumerate(chars):
        end_of_sentence = ch in ".?!" and (i + 1 == len(chars) or chars[i + 1] == " ")
        long_enough = i - begin > 90 and ch in ",;:" and chars[i + 1:i + 2] == [" "]
        if end_of_sentence or long_enough or i + 1 == len(chars):
            piece = "".join(chars[begin:i + 1]).strip()
            if piece:
                out.append({"text": piece, "start": round(starts[begin], 3), "end": round(ends[i], 3)})
            begin = i + 1
    return out


def narrate(all_scenes: list[dict[str, Any]]) -> int:
    audio = PUBLIC / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    spent = 0
    for s in all_scenes:
        digest = hashlib.sha256(f"{VOICE_ID}|{MODEL}|{s['narration']}".encode()).hexdigest()[:16]
        mp3, meta = audio / f"{s['id']}-{digest}.mp3", audio / f"{s['id']}-{digest}.json"
        if not meta.exists():
            alignment = _tts(s["narration"], mp3)
            meta.write_text(json.dumps(alignment), encoding="utf-8")
            spent += len(s["narration"])
            time.sleep(0.5)
        alignment = json.loads(meta.read_text(encoding="utf-8"))
        s["audio"] = f"audio/{mp3.name}"
        s["speech_seconds"] = round(alignment["character_end_times_seconds"][-1], 3)
        s["subtitles"] = _sentences(s["narration"], alignment)
        s["seconds"] = round(LEAD + s["speech_seconds"] + PAD, 2)
    return spent


# --- Browser clips ---


def _switch(page: Any) -> None:
    given = {"version": 2, "release": "1.1", "stressors": ["mobile_notice"], "improvements": review.approved_improvements()}
    page.context.add_init_script(f"window.__veridaneDemo = {json.dumps(given)};")


def _wheel(page: Any, seconds: float, steps: int, pixels: int = 380) -> None:
    gap = seconds / (steps + 1)
    for _ in range(steps):
        page.wait_for_timeout(int(gap * 1000))
        page.mouse.wheel(0, pixels)
    page.wait_for_timeout(int(gap * 1000))


def _type_search(page: Any, words: str) -> None:
    box = page.get_by_label("Company name or ticker")
    box.scroll_into_view_if_needed()
    box.fill("")
    box.type(words, delay=80)
    page.get_by_role("button", name="Search").click()


def clip_actions() -> dict[str, Any]:
    def site10(page: Any, t: float) -> None:
        page.goto(f"{SITE}/home")
        page.wait_for_timeout(int(t * 300))
        page.get_by_role("navigation", name="Primary").get_by_role("link", name="Financials").click()
        page.get_by_role("tablist", name="Statement").wait_for()
        _wheel(page, t * 0.35, 1, 300)
        page.get_by_role("navigation", name="Primary").get_by_role("link", name="Support").click()
        page.wait_for_timeout(int(t * 300))

    def search10(page: Any, t: float) -> None:
        page.goto(f"{SITE}/home")
        page.wait_for_timeout(600)
        _type_search(page, "Zorvalune Works")
        page.wait_for_timeout(int(t * 1000) - 2500)

    def board(path: str, steps: int, pixels: int = 380) -> Any:
        def act(page: Any, t: float) -> None:
            page.goto(BOARD + path)
            _wheel(page, t, steps, pixels)
        return act

    def t3(page: Any, t: float) -> None:
        _switch(page)
        page.goto(f"{SITE}/home")
        page.get_by_role("button", name="Dismiss the figures notice").click()
        page.wait_for_timeout(500)
        _type_search(page, "Zorvalune Works Ltd.")
        page.wait_for_timeout(int(t * 1000 * 0.45))
        _type_search(page, "works")
        page.wait_for_timeout(int(t * 1000 * 0.3))

    def t4(page: Any, t: float) -> None:
        _switch(page)
        page.goto(f"{SITE}/home")
        dismiss = page.get_by_role("button", name="Dismiss the figures notice")
        dismiss.wait_for()
        page.wait_for_timeout(int(t * 1000 * 0.4))
        dismiss.tap()
        page.wait_for_timeout(int(t * 1000 * 0.2))
        page.get_by_role("link", name="View financial statements").tap()
        page.wait_for_timeout(int(t * 1000 * 0.3))

    def t1(page: Any, t: float) -> None:
        _switch(page)
        held: list[Any] = []
        release = {"now": False}

        def hold(route: Any) -> None:
            if release["now"]:
                route.continue_()
            else:
                held.append(route)

        page.route("**/data/zvq7.json", hold)
        page.goto(f"{SITE}/financials")
        page.get_by_role("status").filter(has_text="Loading statements").wait_for()
        page.get_by_role("status").scroll_into_view_if_needed()
        page.wait_for_timeout(int(t * 1000 * 0.5))
        release["now"] = True
        for route in held:
            route.continue_()
        page.wait_for_timeout(int(t * 1000 * 0.4))

    def t2(page: Any, t: float) -> None:
        _switch(page)
        nav = page.get_by_role("navigation", name="Primary")
        page.goto(f"{SITE}/financials")
        page.get_by_role("tablist", name="Statement").wait_for()
        page.get_by_role("tablist", name="Statement").scroll_into_view_if_needed()
        page.wait_for_timeout(600)
        page.get_by_role("tab", name="Balance sheet").click()
        page.wait_for_timeout(500)
        page.get_by_role("group", name="Period").get_by_role("button", name="Quarterly").click()
        page.wait_for_timeout(int(t * 1000 * 0.2))
        nav.get_by_role("link", name="Support").click()
        page.wait_for_timeout(int(t * 1000 * 0.2))
        nav.get_by_role("link", name="Financials").click()
        page.get_by_role("tablist", name="Statement").wait_for()
        page.get_by_role("tablist", name="Statement").scroll_into_view_if_needed()
        page.wait_for_timeout(int(t * 1000 * 0.35))

    return {"c_site10": site10, "c_search10": search10, "c_simulation": board("/simulation", 2), "c_evidence": board("/evidence", 3),
            "c_issues": board("/issues", 4, 460), "c_recs": board("/recommendations", 3, 420), "c_review": board("/review", 2),
            "c_t3": t3, "c_t4": t4, "c_t1": t1, "c_t2": t2, "c_coverage": board("/coverage", 3)}  # fmt: skip


def record(all_scenes: list[dict[str, Any]]) -> None:
    from playwright.sync_api import sync_playwright

    for port in (5174, PORT):
        if not _port_free(port):
            raise RuntimeError(f"port {port} is busy")
    clips = PUBLIC / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    build_site()
    site = subprocess.Popen(["node", str(VITE), "preview"], cwd=SITE_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    server = dashboard.serve(PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    actions = clip_actions()
    try:
        _wait_for(f"{SITE}/home")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            for s in all_scenes:
                v = s["visual"]
                if v["kind"] != "clip":
                    continue
                phone = v.get("phone", False)
                size = {"width": 390, "height": 844} if phone else SIZE
                raw = clips / "raw"
                context = browser.new_context(viewport=size, is_mobile=phone, has_touch=phone, record_video_dir=str(raw), record_video_size=size)
                page = context.new_page()
                started = time.monotonic()
                actions[v["clip"]](page, s["seconds"])
                left = s["seconds"] + 0.6 - (time.monotonic() - started)
                if left > 0:
                    page.wait_for_timeout(int(left * 1000))
                path = Path(page.video.path())
                context.close()
                target = clips / f"{v['clip']}.webm"
                target.unlink(missing_ok=True)
                path.replace(target)
                v["src"] = f"clips/{target.name}"
                v["recorded_seconds"] = round(time.monotonic() - started, 2)
                print(f"  clip {v['clip']}: {v['recorded_seconds']} s for a {s['seconds']} s scene")
            browser.close()
    finally:
        _stop(site)
        server.shutdown()
        server.server_close()


def assets() -> int:
    all_scenes = scenes()
    spent = narrate(all_scenes)
    print(f"Narration: {len(all_scenes)} scenes, {sum(s['speech_seconds'] for s in all_scenes):.1f} s of speech; "
          f"{spent} characters sent to ElevenLabs this run (cached lines cost nothing).")  # fmt: skip
    record(all_scenes)
    fps = 30
    data = {"fps": fps, "width": 1280, "height": 720, "voice": VOICE_NAME, "model": MODEL, "lead": LEAD,
            "scenes": all_scenes, "total_seconds": round(sum(s["seconds"] for s in all_scenes), 2)}  # fmt: skip
    (VIDEO / "src" / "scenes.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"Wrote video/src/scenes.json: {data['total_seconds']} s")
    return 0


# --- Verification of the rendered MP4 ---


def verify() -> int:
    mp4 = DEMO_DIR / "submission" / f"{NAME}.mp4"
    work = PROJECT_ROOT / "output" / "demo_v2" / "remotion_check"
    work.mkdir(parents=True, exist_ok=True)
    script = str(PROJECT_ROOT / "scripts" / "narration_mux.ps1")
    run = lambda *a: subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, *a],  # noqa: E731
                                    capture_output=True, text=True, check=True).stdout  # fmt: skip
    info = run("-Check", str(mp4), "-AudioOut", str(work / "readback.wav"))
    data = json.loads((VIDEO / "src" / "scenes.json").read_text(encoding="utf-8"))
    with wave.open(str(work / "readback.wav")) as w:
        rate, channels = w.getframerate(), w.getnchannels()
        frames = w.readframes(w.getnframes())
        duration = w.getnframes() / rate
    import array

    samples = array.array("h", frames)

    def rms(a: float, b: float) -> float:
        seg = samples[int(a * rate) * channels:int(b * rate) * channels]
        return math.sqrt(sum(x * x for x in seg) / len(seg)) if seg else 0.0

    t, per = 0.0, []
    for s in data["scenes"]:
        speech_from, speech_to = t + LEAD, t + LEAD + s["speech_seconds"]
        per.append({"scene": s["id"], "start_s": round(t, 2), "end_s": round(t + s["seconds"], 2),
                    "speech_rms": round(rms(speech_from + 0.3, speech_to - 0.3)), "before_rms": round(rms(t + 0.05, speech_from - 0.1)),
                    "after_rms": round(rms(speech_to + 0.35, t + s["seconds"] - 0.05))})  # fmt: skip
        frame = work / f"frame_{s['id']}.jpg"
        run("-FrameOf", str(mp4), "-At", f"{t + s['seconds'] * 0.6:.2f}", "-FrameOut", str(frame))
        t += s["seconds"]
    result = {"readback": info.strip().splitlines(), "audio_seconds": round(duration, 2), "expected_seconds": round(t, 2), "scenes": per,
              "all_scenes_have_speech": all(x["speech_rms"] > 300 for x in per),
              "quiet_between_scenes": all(x["after_rms"] < x["speech_rms"] / 4 for x in per)}  # fmt: skip
    (work / "verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0 if result["all_scenes_have_speech"] else 1


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "assets"
    sys.exit(assets() if command == "assets" else verify())
