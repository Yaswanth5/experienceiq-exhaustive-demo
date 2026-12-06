# 13. Demo Script

Target: 12 minutes. Use recorded analysis and say so at the start.

## 13.1 Before starting

- Start all local services.
- Check them, then turn off internet.
- Load the saved main run and one prepared comparison.
- Confirm the simulated-data banner.
- Keep one recommendation in `pending_review`.
- Have backup screenshots ready.

## 13.2 What to show and say

| Time | Show | Say |
|---|---|---|
| 0:00 | Title | "The companies, prices, and visits are invented. No real company is involved. Today's AI analysis is recorded." |
| 0:45 | Test site with friction off and on | "We planted this problem to check whether the system finds it. The agents cannot see the answer." |
| 2:00 | Local Playwright session | "This is our own site. Outside addresses are blocked." |
| 3:15 | Event timeline | "Events are records. Code calculates the numbers." |
| 4:15 | Issue | "This is a pattern, not yet a cause." |
| 5:15 | Journey and counterexample | "We also look for visits that do not fit." |
| 6:15 | Root causes | "These ideas compete. Here is evidence for and against." |
| 7:30 | Comparison | "This result applies only to our simulation." |
| 8:30 | Recommendation and approval | "A person decides. Approval does not change the site." |
| 10:00 | Evaluation | "These are our hits, misses, and false alarms." |
| 11:15 | Audit | "We can trace this claim to its source." |

Use only saved, real project results. If a target was missed, show it. If the comparison did not pass, show that result.

## 13.3 Likely questions

**Is this real market data?**
No. It is all invented.

**Did agents just find what you planted?**
Partly. That is the test. We hide the answers, add decoys, and compare with simple rules. We still designed both sides, so this does not prove real-world performance.

**Why use AI?**
Rules count well. Agents group evidence, compare stories, explain uncertainty, and suggest tests. The rules-only result shows whether they help.

**Can it change the website?**
No. Agents have no such tool, and there is no deployment endpoint.

**What if AI is wrong?**
Checks catch broken citations and numbers. They cannot catch every weak argument, so a person reviews it.

## 13.4 Backup plan

| Problem | Action |
|---|---|
| Model unavailable | Stay in replay |
| Browser fails | Show saved test-site screenshots |
| API fails | Show saved report |
| Dashboard fails | Show screenshots and JSON evidence |
