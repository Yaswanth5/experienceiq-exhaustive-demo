# 10. Security and Privacy

## 10.1 Data promise

Use only invented people, companies, and prices. `data_class` accepts only `simulated`. Real customer data would need a new design and formal review.

Live Claude calls send synthetic records outside the laptop. Show this before each live run. Replay sends nothing.

## 10.2 Threats and controls

| Threat | Control | Test |
|---|---|---|
| Automated visit to a real website | Allow exact local addresses; block all others | Try blocked hosts and redirects |
| Agent changes code | No built-in tools; empty working folder | Try file, shell, and web actions |
| Hidden instructions in data | Approved text codes; no write tools | Insert hostile text |
| Agent reads answers | Separate database; no path given | Check tools and process settings |
| Fake events | Short-lived run token; source and size checks | Use wrong and expired tokens |
| Browser attack on local API | Exact CORS list, SameSite cookie, CSRF token | Send requests from another origin |
| Wrong approval | Roles, own-version rule, state check | Permission tests |
| Secret leak | Environment or secret store; redacted logs | Secret scan |
| Changed evidence | Hashes and add-only triggers | Try to edit a row |
| Harmful page text | React escaping, no raw HTML, CSP | Try script injection |
| Bad package | Locked versions and review | Dependency scan |

Playwright blocking must cover redirects, WebSockets, popups, downloads, and service workers. Disable service workers. Add a local proxy or firewall rule if tests find a gap.

## 10.3 Access

| Role | Read results | Read audit | Run | Edit recommendation | Decide |
|---|---|---|---|---|---|
| Viewer | Yes | No | No | No | No |
| Operator | Yes | No | Yes | No | No |
| Analyst | Yes | Yes | No | Yes | No |
| Approver | Yes | Yes | No | No | Yes |
| Assessor | Yes | Yes | No | No | No |

Generate passwords during setup. Do not commit them. Store only password hashes. Sign out after 30 idle minutes. Limit failed sign-ins.

## 10.4 Secrets

Never commit API keys, databases, or raw runs. This demo uses no Claude credential: agent outputs are precomputed in interactive Claude Code sessions (`precomputed_agent_outputs.md`).

**Planned, not built:** if a live analysis worker is added, only it may hold the Claude credential, and browsers never receive it. An Agent SDK adds its settings to the worker's inherited environment, so such a worker must start with a small approved environment and inherit no unrelated secrets.

## 10.5 Retention

| Data | Keep |
|---|---|
| Smoke run | 7 days |
| Tuning run | 30 days |
| Submitted main run | Until project closes |
| Operating logs | 30 days |
| Approval audit | With submitted run |

Deletion is manual in version 1. The deletion record keeps counts, not deleted content. SDK transcript files also need a defined location and deletion check before live runs.

## 10.6 Honest labels

| Label | Meaning |
|---|---|
| Observed in simulation | Directly recorded |
| Calculated | Made by code from records |
| Inferred | Reasoned guess about a goal |
| Hypothesis | Possible cause |
| Supported | Evidence agrees but does not prove it |
| Verified in simulation | Passed every check |
| Recommended | A person still needs to decide |

Never call our results "real customer insight" or "proven uplift."

## 10.7 Before public sharing

Check the Veridane name, company names, licences, and screenshots. Use no real company's name. Add:

> Independent educational demonstration. Not affiliated with any real company or organisation. All companies, figures and visits are fictional.

This sentence does not replace permission where permission is needed.
