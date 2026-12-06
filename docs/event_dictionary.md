# 5. Event Dictionary

## 5.1 Fields on every event

The browser sends these names. The database stores some of them under shorter names, shown in the last column. The exact rules are in `backend/tracking/schemas.py`. `event_core_setup.md`, section 3, lists the limits.

| Field | Type | Meaning | Stored as |
|---|---|---|---|
| `event_id` | UUID | Prevents duplicates | `event_id` |
| `schema_version` | `1.0` | Event format | `schema_version` |
| `data_class` | `simulated` | Required label | on the session |
| `source` | `veridane_tracker` | Which tracker sent it | `source` |
| `run_id` | text | Run | on the session |
| `session_id` | text | Visit | `session_id` |
| `sequence_number` | integer from 1 | Order across pages | `seq` |
| `event_type` | enum | One type from Section 5.2 | `type` |
| `mono_ms` | number ≥ 0 | Time since session start | `mono_ms` |
| `occurred_at` | time with time zone | Browser clock | `occurred_at` (UTC) |
| `page_path` | fixed path, such as `/financials` | Page | `page_id` (page code) |
| `page_load_id` | UUID | One page load | `page_load_id` |
| `element_id` | text or null | Approved tracking name | `element_id` |
| `device` | `desktop` or `mobile` | Test device | `device` |
| `viewport` | object | Width and height | `viewport_json` |
| `event_properties` | object | Fields for this type | `payload_json` |

The server adds `received_at`. It rejects unknown fields and events over 8 KB (8,192 bytes).

The sequence number and session start time are kept in browser tab storage. They continue across page loads in one tab. Version 1 does not support more than one tab. After a full reload, use the browser's time origin plus `performance.now()` to keep `mono_ms` consistent.

## 5.2 Event types

| Type | When | `event_properties` |
|---|---|---|
| `session_start` | Visit begins | `entry_page` |
| `session_end` | Visit ends | `reason`, `dropped_count` |
| `page_view` | Page becomes usable | `from_page`, `load_ms` |
| `page_hidden` | Page hides | `visible_ms` |
| `click` | Click or tap | `x`, `y`, `target_kind`, `enabled` |
| `ui_response` | Page reacts | `cause_event_id`, `response_kind`, `delay_ms` |
| `scroll_sample` | At most 4 per second | `from_y`, `to_y` |
| `search_submit` | Search starts | `query_token`, `query_length` |
| `search_result` | Results appear | `result_count`, `latency_ms` |
| `result_open` | Result chosen | `rank`, `company_id` |
| `filter_change` | Filter changes | `filter_id`, `active_count` |
| `tab_change` | Page tab changes | `from_tab`, `to_tab` |
| `form_start` | First field used | `form_id` |
| `field_error` | Field check fails | `form_id`, `field_id`, `error_code` |
| `form_submit` | Submit attempted | `form_id`, `result` |
| `request_end` | Local request ends | `route_id`, `status`, `duration_ms` |
| `client_error` | Page script fails | `error_code`, `component` |
| `layout_shift` | Page moves unexpectedly | `score`, `nearby_element` |
| `viewport_cover` | Something covers a control | `cover_id`, `target_id`, `cover_ratio` |
| `state_loss` | Site loses choices | `state_kind`, `before_count`, `after_count` |
| `goal_visible` | A recorded goal succeeds | `goal_type` |
| `help_open` | Help opens | `source_page` |
| `download_attempt` | Download clicked | `file_kind` |
| `download_result` | Download ends | `result`, `error_code` |

### Goals

`goal_visible` has one `goal_type`. The allowed words are listed in `event_core_setup.md`, section 4. The Veridane site sends these three:

| `goal_type` | Sent when |
|---|---|
| `statement_opened` | A statement has loaded, and at least one real figure is fully on screen and not covered |
| `periods_compared` | At least two different reporting periods of the same statement are fully on screen together |
| `period_changed` | The Annual/Quarterly setting changed and the table is visible |

- **Switching Annual/Quarterly alone is not comparing.** It counts only if two periods are then on screen together.
- **These goals show what was visible, not what the visitor understood.** `periods_compared` is not proof of a real comparison or of task success. On a desktop it is usually sent as soon as the table opens.

`alert_saved` is listed for a later page and is not sent yet. Details and limits are in `frontend/site/README.md`.

**Page codes:** `home`, `search`, `quote`, `company`, `financials`, `chart`, `screener`, `watchlist`, `alerts`, `compare`, `news`, `calendar`, `dividends`, `register`, `market`, `download`, `learn`, `support`.

## 5.3 Sample event

```json
{
  "event_id": "018f0a4c-7a11-7cc2-9f10-000000000001",
  "schema_version": "1.0",
  "data_class": "simulated",
  "source": "veridane_tracker",
  "run_id": "RUN-MAIN-001",
  "session_id": "SES-000142",
  "sequence_number": 18,
  "event_type": "click",
  "mono_ms": 24310.4,
  "occurred_at": "2027-01-15T10:14:24.310Z",
  "page_path": "/financials",
  "page_load_id": "018f0a4c-7a11-7cc2-9f10-000000000002",
  "element_id": "fin.tab.balance_sheet",
  "device": "desktop",
  "viewport": {"width": 1440, "height": 900},
  "event_properties": {"x": 602, "y": 318, "target_kind": "tab", "enabled": true}
}
```

A matching page response has its own event:

```json
{
  "event_id": "018f0a4c-7a11-7cc2-9f10-000000000003",
  "schema_version": "1.0",
  "data_class": "simulated",
  "source": "veridane_tracker",
  "run_id": "RUN-MAIN-001",
  "session_id": "SES-000142",
  "sequence_number": 19,
  "event_type": "ui_response",
  "mono_ms": 24402.7,
  "occurred_at": "2027-01-15T10:14:24.403Z",
  "page_path": "/financials",
  "page_load_id": "018f0a4c-7a11-7cc2-9f10-000000000002",
  "element_id": "fin.tab.balance_sheet",
  "device": "desktop",
  "viewport": {"width": 1440, "height": 900},
  "event_properties": {"cause_event_id": "018f0a4c-7a11-7cc2-9f10-000000000001", "response_kind": "content_change", "delay_ms": 92.3}
}
```

## 5.4 Never captured

Passwords, email text, raw key presses, page HTML, cookies, IP addresses, screen recordings, or friction codes. Tests search stored data for these.

## 5.5 Quality checks

| Problem | Action |
|---|---|
| Missing sequence number | Mark session incomplete |
| Duplicate event | Keep the first copy |
| Same sequence, different event | Reject the second and mark incomplete |
| Time goes backward | Keep sequence order and flag the clock |
| No start event | Mark invalid |
| No end after 60 s of silence | Close as `timeout` and flag |
| Dropped events reported | Mark incomplete |
| Unknown page or element | Reject and count |

## 5.6 Keeping the test fair

Some events directly show a symptom. For example, `state_loss` says that choices disappeared. A real app could log this, but it makes detection easier. Report scores **with and without** `state_loss` and `viewport_cover`.
