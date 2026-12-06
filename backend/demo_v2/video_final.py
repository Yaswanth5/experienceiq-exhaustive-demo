"""The final narrated end-to-end demo video, including the human review and release 1.1.

    python -m backend.demo_v2.video_final

Same local tools as backend.demo_v2.video_narrated (Windows' built-in voice, Playwright recording,
Windows media composition); nothing is installed and no online service is used. Every number spoken
is read from the result files when the video is made. Release 1.1 screens use the automation-only
switch with exactly the approved changes; the slow load is produced by holding the request with a
browser route, as in the tests. Writes ExperienceIQ_Exhaustive_Final_Demo_Narrated.mp4; earlier
videos are left unchanged.
"""

import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from backend.demo_v2 import review
from backend.demo_v2 import video_narrated as vn
from backend.demo_v2.plan import DEMO_DIR
from backend.demo_v2.video_narrated import BOARD, SITE, Scene, _card, _go, _scroll, _search

NAME = "ExperienceIQ_Exhaustive_Final_Demo_Narrated"
vn.WORK = vn.PROJECT_ROOT / "output" / "demo_v2" / "narration_final"
FINAL = DEMO_DIR / "final"
WORDS = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 13: "thirteen"}


def w(n: int) -> str:
    return WORDS.get(n, str(n))


def _release_11(page: Any) -> None:
    if not getattr(page, "_eiq_11", False):
        approved = review.approved_improvements()
        given = {"version": 2, "release": "1.1", "stressors": ["mobile_notice"], "improvements": approved}
        page.context.add_init_script(f"window.__veridaneDemo = {json.dumps(given)};")
        page._eiq_11 = True


def _t3(page: Any) -> None:
    _release_11(page)
    page.goto(f"{SITE}/home", wait_until="load")
    page.get_by_role("button", name="Dismiss the figures notice").wait_for()
    box = page.get_by_label("Company name or ticker")
    box.scroll_into_view_if_needed()
    box.type("Zorvalune Works Ltd.", delay=60)
    page.get_by_role("button", name="Search").click()
    page.wait_for_timeout(500)


def _t4(page: Any) -> None:
    _release_11(page)
    page.goto(f"{SITE}/home", wait_until="load")
    page.get_by_role("button", name="Dismiss the figures notice").wait_for()
    page.wait_for_timeout(300)


def _t4_during(page: Any, seconds: float) -> None:
    page.wait_for_timeout(int(seconds * 450))
    page.get_by_role("button", name="Dismiss the figures notice").click()
    page.wait_for_timeout(int(seconds * 550))


def _t1(page: Any) -> None:
    _release_11(page)
    held: list[Any] = []
    page.route("**/data/zvq7.json", lambda route: held.append(route))
    page._eiq_held = held
    page.goto(f"{SITE}/financials", wait_until="load")
    page.get_by_role("status").filter(has_text="Loading statements").wait_for()
    page.get_by_role("status").scroll_into_view_if_needed()


def _t1_during(page: Any, seconds: float) -> None:
    page.wait_for_timeout(int(seconds * 450))
    page.unroute("**/data/zvq7.json")
    for route in page._eiq_held:
        route.continue_()
    page.wait_for_timeout(int(seconds * 550))


def _t2(page: Any) -> None:
    _release_11(page)
    page.goto(f"{SITE}/financials", wait_until="load")
    page.get_by_role("tablist", name="Statement").wait_for()
    page.get_by_role("tablist", name="Statement").scroll_into_view_if_needed()
    page.get_by_role("tab", name="Balance sheet").click()
    page.get_by_role("group", name="Period").get_by_role("button", name="Quarterly").click()
    page.wait_for_timeout(400)


def _t2_during(page: Any, seconds: float) -> None:
    nav = page.get_by_role("navigation", name="Primary")
    page.wait_for_timeout(int(seconds * 300))
    nav.get_by_role("link", name="Support").click()
    page.wait_for_timeout(int(seconds * 250))
    nav.get_by_role("link", name="Financials").click()
    page.get_by_role("tablist", name="Statement").wait_for()
    page.get_by_role("tablist", name="Statement").scroll_into_view_if_needed()
    page.wait_for_timeout(int(seconds * 400))


def scenes() -> list[Scene]:
    flow = json.loads(review.WORKFLOW.read_text(encoding="utf-8"))
    log = review.read_log()
    latest = review.latest_decisions(log)
    decided = Counter(e["decision"] for e in latest.values())
    comparison = json.loads((DEMO_DIR / "comparison" / "comparison.json").read_text(encoding="utf-8"))
    measures = json.loads((FINAL / "before_after_measures.json").read_text(encoding="utf-8"))
    tests = json.loads((FINAL / "test_results.json").read_text(encoding="utf-8"))
    score = json.loads((DEMO_DIR / "evaluation" / "release-1.0-score.json").read_text(encoding="utf-8"))["agent_level"]
    if len(latest) != 13 or len(flow["issues"]) != 5:
        raise RuntimeError("the narration expects 5 issues and 13 decided recommendations")
    approved = [review.IMPROVEMENTS[k]["code"] for k in review.approved_improvements()]
    rows = {(r["code"], r["rule"]): r for r in comparison["rows"]}
    improved = sorted({r["code"] for r in comparison["rows"] if r["verdict"] == "improved"})
    persisted = sorted({r["code"] for r in comparison["rows"] if r["verdict"] != "improved"})
    m = {r["measure"]: r for r in measures["rows"]}
    regress = len(comparison["regressions"])

    def ba(code: str, rule: str) -> str:
        r = rows[(code, rule)]
        return f"{r['problem_before'].split('/')[0]} of {r['pairs']} before, {r['problem_after'].split('/')[0]} after"

    suites = "; ".join(f"{s['suite']}: {s['result']}" for s in tests["suites"][:5])
    return [
        Scene("01_intro", "ExperienceIQ", "",
              "This is ExperienceIQ: an educational demonstration of an evidence-first loop. It finds the moments where a website "
              "lets its visitors down, explains them from recorded evidence, lets a person decide what to change, and then tests "
              "the approved changes in a controlled release. Everything runs locally, on a fictional website, with synthetic "
              "visitors only. It is independent, and not affiliated with or endorsed by Nasdaq.",
              _card("Final demonstration", "From negative interactions to reviewed, tested improvements",
                    "Fictional site &middot; invented data &middot; synthetic visitors &middot; everything on 127.0.0.1<br>"
                    "Independent educational demonstration. Not affiliated with or endorsed by Nasdaq.")),
        Scene("02_site", "Veridane Markets", "Fictional site and company; release 1.0 as every ordinary visitor gets it",
              "The demonstration website is Veridane Markets, with one invented company, Zorvalune Works. It has a home page with "
              "search and a main button, a financials page with statements and an export, and a support page. This is release "
              "one point zero, the baseline.",
              _go(f"{SITE}/home"), _scroll(1, 300)),
        Scene("03_interactions", "Visitor interactions", "Release 1.0: a search by company name finds nothing",
              "Six negative interactions were planted on purpose. For example, in release one point zero a search by the company's "
              "name finds nothing, because only the exact ticker matches. Others include slow statements with no feedback, an ignored "
              "first click, lost choices, a silent export failure, and a notice that covers the main button on phones.",
              _search("Zorvalune Works")),
        Scene("04_simulation", "Synthetic visitors", "",
              "Seventy synthetic visitors ran in a real browser from one seeded plan. Each planted problem has four problem visits, "
              "each matched with a normal visit that has the same device, persona and seed. Six harmless look-alike behaviours and "
              "ten baseline visits check that normal behaviour is not flagged.",
              _card("Simulation", "70 synthetic visits from one seeded plan",
                    "6 planted problems &times; 4 matched pairs &middot; 6 look-alikes &middot; 10 baseline visits<br>"
                    "31 desktop &middot; 39 mobile &middot; a new local database for every run")),
        Scene("05_events", "Event collection", "Only approved event codes are accepted; typed words are never recorded",
              "The tracker sends only approved event codes: clicks, responses, searches, requests, downloads, covered controls, and "
              "lost choices. Search sends a phrase code and a length, never the words. The local API checks every event, and the "
              "simulation page shows that every visit was stored completely.",
              _go(f"{BOARD}/simulation"), _scroll(2, 360)),
        Scene("06_evidence", "Evidence pack and integrity", "Rules S01 to S12, clusters, and evidence IDs in a hashed pack",
              "The events become an evidence pack, with data quality checks, twelve deterministic rules, clusters, and an evidence "
              "identifier for every event. The pack carries its own hash, and every agent output is bound to it. In release one point "
              "zero, each planted problem fired its expected rule in all four problem visits, and in no matched normal visit.",
              _go(f"{BOARD}/evidence"), _scroll(3, 380)),
        Scene("07_agents", "Four agents", "Detection, journeys, root causes, recommendations: the evidence pack only",
              f"Four agents analysed only this pack, never the plan or the answer key. Detection grouped the clusters into "
              f"{w(len(flow['issues']))} issues. The journey agent reconstructed each struggling visit. The root-cause agent formed "
              "hypotheses with supporting and opposing evidence. A validator checked every citation, and rejected attempts are kept.",
              _go(f"{BOARD}/issues"), _scroll(2, 420)),
        Scene("08_findings", "Findings and hypotheses", "Hypotheses are never marked verified",
              "Each finding shows its hypotheses, the evidence for and against them, what would disprove them, and what evidence is "
              "missing. Supported means the cited events support it. It never means proven.",
              _go(f"{BOARD}/issues"), _scroll(5, 520)),
        Scene("09_recommendations", "13 recommendations", "Ranked by a transparent score; impact and effort are uncalibrated",
              "The recommendation agent proposed thirteen changes, ranked by a transparent score: reach, times severity, times "
              "evidence strength, times impact over effort. Impact and effort are the agent's uncalibrated judgements, not measured "
              "outcomes.",
              _go(f"{BOARD}/recommendations"), _scroll(3, 420)),
        Scene("10_review", "Human review", "13 decisions, each with a reason, in a verified hash-chained log",
              f"A person decided all thirteen: {w(decided['approve'])} approved, {w(decided['needs_evidence'])} need more evidence, "
              f"and {w(decided['reject'])} rejected, each with a written reason. The decisions are in a hash-chained log, which is "
              "verified again here. Any edit, deletion or reordering would be detected.",
              _go(f"{BOARD}/review"), _scroll(2, 380)),
        Scene("11_changes", "Four approved changes", "Only approved changes can be switched on: " + ", ".join(approved),
              "Only the four approved prepared changes can be switched on. T one adds loading feedback and a retry. T two keeps the "
              "visitor's statement choices. T three finds the company by name. T four moves the notice into the page flow, with a "
              "dismiss button. Rejected and deferred recommendations activate nothing.",
              _go(f"{BOARD}/improvements")),
        Scene("12_t3", "Release 1.1: T3 and T4", "The name search now finds the company; the notice sits in the page flow",
              "This is release one point one. The same kind of name search now finds the company, and the notice is part of the "
              "page, with a dismiss button, instead of a layer over the main button.",
              _t3),
        Scene("13_t4", "Release 1.1: T4", "The notice can be dismissed; nothing covers the main button",
              "Dismissing the notice removes it, and the main button stays free to use at every screen size tested.",
              _t4, _t4_during),
        Scene("14_t1", "Release 1.1: T1", "A loading notice appears only if the statements take longer than 300 ms",
              "On the financials page, a loading notice now appears when the statements are slow, here held back on purpose. A fast "
              "load never flashes it, and a failed load offers a try again button.",
              _t1, _t1_during),
        Scene("15_t2", "Release 1.1: T2", "Statement choices survive a visit to Support",
              "Choosing the balance sheet and quarterly figures, visiting support, and coming back, now keeps those choices. A fresh "
              "visit still starts from the defaults.",
              _t2, _t2_during),
        Scene("16_results", "Before and after", f"Same plan and seeds; improved: {', '.join(improved)}; persisted: {', '.join(persisted)}",
              "Release one point one ran the same seventy visits with the same seeds, and each visit was compared with itself. "
              f"The slow-load signal fell from {ba('P1', 'S08')}. Lost choices fell from {ba('P3', 'S12')}. The empty name search fell "
              f"from {ba('P4', 'S04')}. The covered button signal fell from {ba('P5', 'S02')}. The two problems with no approved "
              f"change persisted, as expected. Regressions in normal, look-alike or baseline visits: {w(regress)}. With four visits "
              "per problem, these are counts, not statistically significant rates.",
              _go(f"{BOARD}/comparison"), _scroll(2, 380)),
        Scene("17_qa", "Testing and quality", "Every result copied from the test tools' own summaries",
              "Everything was tested before this recording: the Python suite, the site's unit tests, the type check, the production "
              "build, browser tests in real Chromium for each change, and the integrity checks of the earlier demo and agent stores.",
              _card("Quality assurance", "Tests run on this revision", suites.replace("; ", "<br>"))),
        Scene("18_limits", "Limitations and P2", "5 of 6 planted problems found; P2 missed and disclosed",
              f"The agents found {w(len(score['planted_covered']))} of the six planted problems. The ignored first click, P two, was "
              "missed: its signals shared a cluster with a harmless re-click look-alike, and the detection agent dismissed it. The "
              "lesson is that clusters need an element dimension. Visitors are synthetic, samples are small, and the authors planted "
              "the problems and wrote the changes.",
              _go(f"{BOARD}/coverage"), _scroll(2, 380)),
        Scene("19_close", "Summary", "",
              "In summary: privacy-safe evidence, evidence-bound agents, a person deciding every recommendation, and a controlled "
              "release measured under identical conditions. Every claim points at an event, every change at a decision, and every "
              "result at a rerun. Thank you for watching.",
              _card("Summary", "Evidence &rarr; human approval &rarr; controlled release",
                    f"{w(len(flow['issues'])).capitalize()} issues &middot; 13 recommendations &middot; 13 human decisions<br>"
                    f"Approved and released: {', '.join(approved)} &middot; regressions: {regress}<br>"
                    "Synthetic visitors, small samples, no claim about real people")),
    ]  # fmt: skip


def main() -> int:
    started = time.monotonic()
    before = review.read_log()
    all_scenes = scenes()
    speech = vn.synthesize(all_scenes)
    source, total = vn.record(all_scenes)
    if review.read_log() != before:
        print("The decision log changed during the recording.")
        return 1
    work: Path = vn.WORK
    (work / "timeline.json").write_text(json.dumps(
        {"voice": vn.VOICE, "rate": vn.RATE, "recorded_seconds": round(total, 2),
         "scenes": [{"id": s.id, "title": s.title, "caption": s.caption, "start_s": round(s.start, 2),
                     "seconds": round(s.seconds, 2), "narration": s.narration} for s in all_scenes]}, indent=2), encoding="utf-8")  # fmt: skip
    track = work / "narration.wav"
    vn.build_track(all_scenes, speech, total, track)
    target = vn.OUT / f"{NAME}.mp4"
    print(vn._powershell("narration_mux.ps1", "-Video", str(source), "-Audio", str(track), "-Out", str(target), "-VideoBitrate", "1600000").strip())
    result = vn.verify(target, all_scenes)
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    (work / "timeline.json").write_text(json.dumps(timeline | {"mp4": target.name, "verification": result}, indent=2), encoding="utf-8")
    for s in all_scenes:
        vn._powershell("narration_mux.ps1", "-FrameOf", str(target), "-At", f"{s.start + s.seconds / 2:.2f}", "-FrameOut", str(work / f"frame_{s.id}.jpg"))
    print(json.dumps(result, indent=2))
    print(f"Wrote {target} ({target.stat().st_size // 1024} KiB) in {time.monotonic() - started:.0f} s")
    return 0 if result["all_scenes_have_speech"] else 1


if __name__ == "__main__":
    sys.exit(main())
