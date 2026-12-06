# Demo video scripts

Two videos, both real headless Chromium recordings of the local site (release 1.0, as every ordinary visitor gets it) and the local review dashboard. Neither recording submits a review decision.

## 1. Narrated submission video (main)

`ExperienceIQ_End_to_End_Demo_Narrated.mp4`: 320.9 s (5:21), 1280x720 H.264 video at 1.6 Mbit/s, AAC 48 kHz stereo narration. Made by `python -m backend.demo_v2.video_narrated`.

How it was made, with tools already on this computer (nothing installed, no paid or online service):

- Voice: Windows' built-in "Microsoft Mark" voice (Windows.Media.SpeechSynthesis, local), speaking rate -4%, via `scripts/narration_tts.ps1`.
- Picture: Playwright's built-in screen recording. Each scene stays on screen exactly as long as its narration; the start of each scene was measured during the recording and its narration was placed at that time (0.25 s after the fade-in).
- MP4: Windows' built-in media composition (Windows.Media.Editing) via `scripts/narration_mux.ps1`.
- No background music: no music file or music tool is available locally, and generated tones would not sound professional; speech only.
- On screen: a scene title (top right), a one-line caption (bottom), and a short fade between scenes.

Verification of the final file (read back from the MP4): duration 320.9 s; one video track (1280x720 H.264) and one audio track (AAC 48000 Hz, 2 channels); the audio extracted again from the MP4 has speech inside every scene's window (RMS 2832-3219) and silence between the end of each scene's narration and the next scene, so no narration runs over another screen; the last scene ends at 319.59 s, before the video ends.

The human-review sentence in scene 13 is built from the decision log at recording time; at recording time no decision had been recorded. Release 1.1 is described as not run.

| # | Starts | Scene title | Caption | Narration (spoken exactly) |
|---|---|---|---|---|
| 1 | 0:00.1 | ExperienceIQ | (title card) | This is ExperienceIQ: an educational demonstration of how a team can find the moments where a website lets its visitors down, and turn that evidence into improvements that people review before anything changes. Everything you will see runs locally, on a fictional website, with synthetic visitors only. |
| 2 | 0:18.1 | The problem | (title card) | Ignored clicks, slow pages, searches that find nothing, choices that disappear, and silent failures all cost visitors time and trust, yet they rarely stand out in ordinary analytics. The objective is a complete and honest loop: observe these moments with privacy-safe events, analyse them with evidence-bound agents, and keep every decision with a person. |
| 3 | 0:40.7 | Veridane Markets | Fictional site, release 1.0: what every ordinary visitor gets | This is Veridane Markets, the fictional demonstration website, with an invented company called Zorvalune Works. It is shown here as release one point zero, exactly as every ordinary visitor gets it. |
| 4 | 0:55.2 | Planted problem: name search | Searching by company name finds nothing in release 1.0 | Six problems were planted on purpose. Here is one of them: searching for the company by its name finds nothing, because release one point zero only matches the exact ticker. |
| 5 | 1:07.3 | Privacy by design | Only a fixed phrase code and the query length are recorded | The ticker works. Notice what the tracker keeps: only a fixed phrase code and the length of the query. The words a visitor types are never recorded. |
| 6 | 1:17.9 | The financials page | Statements are fetched; more planted problems live here | On the financials page, the statements are fetched from the server. Other planted problems live here: slow statements with no loading feedback, an ignored first click on a tab, choices lost after visiting another page, and a CSV export that fails silently. A sixth, a notice that covers the main button on phones, is on the home page. |
| 7 | 1:39.6 | Synthetic visitors | (title card) | Seventy synthetic visitors were run in a real browser from one seeded plan: thirty-one on desktop and thirty-nine on mobile. Each planted problem has four problem visits, each matched with a normal visit that has the same device, persona and seed. Six look-alike behaviours and ten baseline visits check that normal behaviour is not flagged. The visitors react only to what the page shows. |
| 8 | 2:04.3 | The review dashboard | Every panel says where its data came from | Everything comes together in the local review dashboard. The lifecycle at the top shows each stage, and every panel carries a badge that says where its data came from: the source code, the simulation, the agents, code, or a human decision. |
| 9 | 2:19.6 | Coverage, measured honestly | 40 classes assessed; only executed classes count as covered | Thirty-two interactions were inventoried from the source code, and forty classes of negative interaction were assessed. Eighteen were executed in the simulation. The rest are reported as designed only, untestable, known gaps, or not applicable, rather than counted as covered. |
| 10 | 2:37.5 | From events to evidence | Rules S01 to S12 applied to every session; hits grouped into clusters | The tracker's events become an evidence pack. Twelve deterministic rules, such as repeated clicks, a click with no response, or an empty search, are applied to every session, and their hits are grouped into clusters by page and rule. In release one point zero, every planted problem fired its expected rule in all four problem visits, and no matched normal visit did. |
| 11 | 3:00.9 | Four agents | Detection, journeys, root causes, recommendations: evidence pack only | Four specialist agents analysed only this evidence pack. They never saw the plan or the answer key. The detection agent grouped the clusters into five issues. The journey agent reconstructed each struggling visit, step by step. The root-cause agent proposed hypotheses, with supporting and opposing evidence. An automatic validator checked every output, and earlier attempts that broke its rules are kept, not hidden. |
| 12 | 3:28.9 | 13 recommendations | Ranked by a transparent score; every hypothesis status shown | The recommendation agent proposed thirteen changes. They are ranked by a transparent score, and each shows the hypothesis it depends on. Four rest on supported hypotheses, four on untested hypotheses, three are inconclusive, and two are weakened by the evidence. Supported never means proven: no hypothesis is marked as verified. |
| 13 | 3:51.8 | The human approval gate | Approve, reject or needs more evidence; a reason is required | Nothing changes without a person. For each recommendation, the reviewer chooses approve, reject, or needs more evidence, and must give a reason. An approval must name one prepared change explicitly. Every decision is appended to a hash-chained log, so any edit is detected. At the time of this recording, no decision has been recorded: the human review is pending. |
| 14 | 4:16.0 | Controlled improvement | Prepared changes stay off until a person approves them | Four candidate changes are prepared in the code, but all of them are switched off. Only a change a person approves can be switched on, and only in a release one point one rerun with the same plan and seeds. That rerun, and its before and after comparison, have not been run: they wait for the human review. |
| 15 | 4:34.9 | The actual result | 5 of 6 planted problems found; P2 missed and disclosed | Offline, the agents' issues were compared with the hidden plan. Five of the six planted problems were found, with no false issue. The ignored first click, problem P two, was missed: its signals share a cluster with a harmless re-click look-alike, and the detection agent dismissed that cluster as ordinary tab use. This limitation is reported as it is. |
| 16 | 4:58.2 | Limits and next steps | (title card) | These are synthetic visitors and small samples, so nothing here is a claim about real people, and no statistical significance is claimed. The agent outputs were written in Claude Code sessions and are replayed, not generated live. Next come the human review, and then the release one point one rerun of the approved changes. Thank you for watching. |

## 2. Original silent recording (kept unchanged)

`ExperienceIQ_End_to_End_Demo.webm`: 139.8 s, 1280x720 WebM/VP8, no audio, made by `python -m backend.demo_v2.video`. (The earlier figure of 152 s was the recorder's total running time, including the site build.) Captions on screen:

| # | Screen | Caption (as shown) | Seconds |
|---|---|---|---|
| 1 | Title card | From planted negative interactions to reviewed, testable improvements. Fictional site, invented data, synthetic visitors only. Everything runs locally on 127.0.0.1. Recorded with Playwright; captions describe what is shown. | 8 |
| 2 | Site, Home | Veridane Markets: the fictional site, release 1.0, exactly as every ordinary visitor gets it. | 5 |
| 3 | Search "Zorvalune" | Planted problem P4: release 1.0 finds the company only by its exact ticker, so a name search returns nothing. | 6 |
| 4 | Search "ZVQ7" | The ticker works. The tracker records only a fixed phrase code and the query length, never the typed words. | 6 |
| 5 | Site, Financials | Financials: statements are fetched; the CSV export (P6) fails silently when the server errors. | 6 |
| 6 | Card | How the evidence was produced: 70 synthetic visits (31 desktop, 39 mobile) from a seeded plan... | 7 |
| 7 | Dashboard overview | The review dashboard: every panel says where its data came from. | 6+ |
| 8 | Inventory | Website inventory, derived from the source code. | 4+ |
| 9 | Coverage | Negative-interaction catalogue: executed, designed, untestable, gaps and not applicable are reported separately. | 6+ |
| 10 | Simulation | Release 1.0 simulation: visits, devices and end reasons. | 5+ |
| 11 | Evidence | Evidence pack: data quality, rule hits and clusters (unchanged V1 analysis code). | 6+ |
| 12 | Issues | Four-agent analysis: issues, journeys and root-cause hypotheses, each cited to evidence. Hypotheses are never marked verified. | 8+ |
| 13 | Recommendations | Ranked recommendations with their factors. Every decision is left to a person: approve, reject or needs more evidence. | 8+ |
| 14 | Review log | The decision log is hash-chained; an edited log is refused. This recording submits no decision. | 6 |
| 15 | Improvements | Prepared changes stay off until a person approves them; then only a release 1.1 run switches them on. | 6 |
| 16 | Comparison | Release 1.1 rerun with the same plan and seeds, compared visit by visit (shown when it exists). | 6+ |
| 17 | Evaluation | Offline evaluation against the hidden plan. The agents never see it. | 6+ |
| 18 | Limits card | Synthetic visitors and small samples: no claim about real people and no statistical significance. Agent outputs were written in Claude Code sessions on a subscription login (no API key) and are replayed. | 8 |

