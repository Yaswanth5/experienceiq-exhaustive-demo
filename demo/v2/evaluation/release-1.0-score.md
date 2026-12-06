# Offline evaluation: release-1.0 (RUN-YGXW4TC32GOAXT2MD7KPHTXWNS)

Release 1.0; improvements: none. Synthetic visitors only. Hidden data: not for agents.

## 1. Did each planted cause produce its signal?

| Problem | Expected rule(s) | Problem visits with rule | Normal visits with rule | Reproduced | Clean controls | Goal reached (problem / normal) |
|---|---|---|---|---|---|---|
| P1 Slow statements, no loading feedback | S08 | S08: 4/4 | S08: 0 | yes | yes | 0 / 4 |
| P2 First tab click ignored | S02 | S02: 4/4 | S02: 0 | yes | yes | 4 / 4 |
| P3 Statement choices lost after visiting Support | S12 | S12: 4/4 | S12: 0 | yes | yes | 4 / 4 |
| P4 Search by company name finds nothing | S04, S03 | S04: 4/4, S03: 4/4 | S04: 0, S03: 0 | yes | yes | 4 / 4 |
| P5 Notice layer covers the main button on phones | S02, S01 | S02: 4/4, S01: 4/4 | S02: 0, S01: 0 | yes | yes | 4 / 4 |
| P6 CSV export fails silently | S10 | S10: 4/4 | S10: 0 | yes | yes | 4 / 4 |

## Look-alikes and baseline visits

| Look-alike | Expected | Rules fired | As expected |
|---|---|---|---|
| L1 Deliberate cycling through every statement | no rule fires | none | yes |
| L2 Re-clicking the statement already shown | S02 fires (known false-positive path) | S02 | yes |
| L3 Explorer: repeated ticker searches, each result opened | no rule fires | S12 | no |
| L4 Quick look at the Home figures, then leaves | no rule fires | none | yes |
| L5 Long, calm read of Support | no rule fires | none | yes |
| L6 Two successful downloads | no rule fires | none | yes |

Baseline visits with any rule: 0 of 10.

## 2. Rule-level clusters

| Cluster | Sessions | Rule hits by scenario:role | Mainly planted |
|---|---|---|---|
| `CL-financials-unknown-S02` | 6 | L2:lookalike 2, P2:problem 4 | yes |
| `CL-financials-unknown-S08` | 4 | P1:problem 4 | yes |
| `CL-financials-unknown-S10` | 4 | P6:problem 8 | yes |
| `CL-financials-unknown-S12` | 6 | L3:lookalike 2, P3:problem 4 | yes |
| `CL-home-unknown-S01` | 4 | P5:problem 4 | yes |
| `CL-home-unknown-S02` | 4 | P5:problem 8 | yes |
| `CL-home-unknown-S03` | 4 | P4:problem 4 | yes |
| `CL-home-unknown-S04` | 4 | P4:problem 12 | yes |

Rule-level recall 1.0 (planted patterns with a cluster); precision 1.0 (clusters that are mostly planted-problem hits).

## 3. Agent-level evaluation

Planted problems covered: P1, P3, P4, P5, P6; missed: P2. Recall 0.833, precision 1.0.
Evidence IDs cited: 475; not found in the pack: 0.

| Issue | Clusters cited | Planted problems | Contaminated clusters |
|---|---|---|---|
| Repeated clicks on the home notice banner | CL-home-unknown-S01, CL-home-unknown-S02 | P5 | none |
| Series of searches from the home page | CL-home-unknown-S03, CL-home-unknown-S04 | P4 | none |
| Failed exports on the financials page | CL-financials-unknown-S10 | P6 | none |
| Filter state lost on the financials page | CL-financials-unknown-S12 | P3 | CL-financials-unknown-S12 |
| Long wait then exit on the financials page | CL-financials-unknown-S08 | P1 | none |

Issue-to-problem matching uses the cluster IDs each issue cites. Journey, root-cause and recommendation quality need a person's reading; see the review dashboard.
