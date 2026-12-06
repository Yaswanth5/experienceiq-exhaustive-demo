# Veridane Markets test site

A fictional financial website used to test ExperienceIQ. It shows invented statements for one invented company, Zorvalune Works (`ZVQ7`), in "demo credits". All data is synthetic.

ExperienceIQ is an independent educational project. It uses only simulated visitors and invented companies, and it is not connected with, sponsored by or endorsed by any company, exchange or organisation. Every page shows this notice:

> Independent educational demonstration. Not affiliated with any real company or organisation. All companies, figures and visits are fictional.

Pages: `/home`, `/financials`, `/support`. `/` goes to `/home`. Any other path shows "Page not found".

## 1. Before you start

| Need | Version |
|---|---|
| Node.js | 24 (the project refuses other major versions) |
| Python | 3.12, with the project's `.venv` (for the API and the browser tests) |
| Playwright for Python | 1.65.3, from `requirements.lock` |
| Chromium for Playwright | Installed once with the command below |

From the project folder:

```powershell
python -m pip install -r requirements.lock
python -m playwright install chromium
```

Then install the site's packages:

```powershell
cd frontend/site
npm ci
```

`npm ci` installs the exact versions in `package-lock.json`. Install scripts are turned off in `.npmrc`.

## 2. Addresses and ports

| Part | Address | Port |
|---|---|---|
| Site | `http://127.0.0.1:5174` | 5174 |
| Event API | `http://127.0.0.1:8000` | 8000 |

- **Use `127.0.0.1`, not `localhost`.** The API accepts events only from the exact origin `http://127.0.0.1:5174`.
- **The site will not move to another port.** If 5174 is busy, it stops with an error.

## 3. Run the site

| Goal | Command, run in `frontend/site` |
|---|---|
| Development server | `npm run dev` |
| Type check | `npm run typecheck` |
| Production build (into `dist/`) | `npm run build` |
| Serve the production build | `npm run preview` |

- **Use `preview` for anything that matters.** Only `preview` sends the security headers, including the strict content rules. `dev` is for editing only.
- **The site never reads `.env` files or `VITE_` settings.** The build stops if it finds something that looks like a token or key.
- **A plain visit records nothing.** The tracker starts only when a test runner hands it a run (section 5).

To store events, start the API from the project folder in a second window:

```powershell
python -m backend
```

See `docs/backend_setup.md` for the API.

## 4. Tests

### Website tests (no browser)

```powershell
cd frontend/site
npm test
```

### Real Chromium tests

From the project folder:

```powershell
python -m pytest -W error -rs tests/test_chromium.py tests/test_site_navigation.py tests/test_site_accessibility.py tests/test_site_financials.py tests/test_site_tracker.py tests/test_site_first_click.py
```

- **The tests start their own servers.** They build the site into a temporary folder, serve it on 5174, and start a test API on 8000 with a temporary database.
- **The real database is never used.**
- **Ports 5174 and 8000 must be free.** Stop any site or API you started yourself first.
- **Chromium tests skip instead of failing** if a port is busy, `npm ci` was not run, or Playwright is missing. Always use `-rs` and check that the summary says no tests were skipped.

The full project suite (`python -m pytest -W error -rs`) includes these tests.

## 5. How a test run reaches the browser

The test runner gets a run, a session, and a run token from the API. Before the page loads, it injects them with a Playwright init script:

```js
if (location.origin === "http://127.0.0.1:5174") {
  window.__veridaneRun = {
    run_id: "RUN-…",
    session_id: "SES-…",
    run_token: "<token from the API>",
    ready: (control) => { /* keep control for the test */ },
  };
}
```

1. **One use only.** When the page starts, the tracker reads `__veridaneRun` and deletes it from the page.
2. **All parts must be valid.** If the request cannot be deleted, or any part has the wrong form, tracking stays off.
3. **The token stays in memory.** It is sent only in the `X-Run-Token` request header. It is never saved in browser storage, cookies, the address, events, or logs.
4. **Reloads need the token again.** Browser tab storage keeps the sequence number and unsent events, but not the token. A Playwright init script runs on every page load, so it hands the token over again.
5. **The test gets a control object.** `ready(control)` gives it two calls:
   - `report()`: what the server confirmed, refused, has not confirmed yet, or was dropped.
   - `finish("completed" | "left")`: records `session_end`, sends what is left, and returns the report.

Never put a real token in code, documents, or screenshots. Tokens come from the API at test time.

**Event sending:**
- **Batches:** at most 20 events or 24,000 bytes. When the page closes, at most 50 events or 32,000 bytes.
- **Accepted means confirmed:** an event counts as accepted only when the server says so.
- **Temporary failures are retried:** these are network errors, 429, 500, and 502 to 504. Any other refusal stops tracking for the rest of the session in that tab.

## 6. F03: first tab click ignored

F03 is a test fault. The first statement-tab click does nothing.

It is in `src/behavior/firstTabClick.ts`. The tracker does not use it, and it does not use the tracker.

### Turning it on

Both must be true:

1. **The browser is controlled by a program.** It must report `navigator.webdriver === true`, as Playwright does.
2. **This exact object is set before the page loads**, for example with a Playwright init script:

   ```js
   window.__veridaneBehavior = { version: 1, first_tab_click: "ignore" };
   ```

   An object with any other values, or any extra keys, leaves F03 off. The site reads it once, then deletes it.

**Nothing else turns it on:**
- web addresses, query text, or `#` parts
- cookies, `localStorage`, or `sessionStorage`
- setting the object after the page has started
- ordinary browsing

### What it does

| Action | Result |
|---|---|
| First click on a statement tab that is not already open | The `click` event is recorded as usual. The statement does not change, and no `ui_response` is sent. |
| Next such click | Works normally and sends `ui_response` |
| Click on the tab already open | Works normally and does not count as the first click |
| Annual / Quarterly buttons, arrow keys, clicks made by a script | Work normally and do not count |
| Moving to another page and back | Does not reset F03 |
| Reloading the page | Resets F03 (only if the test injects the object again) |

- **It is predictable.** It uses no randomness or timers.
- **It leaves no sign in the events.** Events look the same with F03 on or off.

## 7. Goals on the Financials page

The tracker sends `goal_visible` with one of these `goal_type` values.

| Goal | Sent when | How often |
|---|---|---|
| `statement_opened` | A statement has loaded, and at least one real figure is fully on screen and not covered | Once each time a statement is shown |
| `periods_compared` | At least two different reporting periods of the same statement are fully on screen together, in the same row | Once per statement for each visit to the page |
| `period_changed` | The Annual/Quarterly setting changed and the table is visible | Each change |

**What counts as "on screen":**
- The figure is not scrolled away, sideways or up and down.
- The figure is not covered by anything.
- The browser tab is visible.
- Empty cells ("not reported") never count.

**When goals are checked:** after the table is drawn, on scroll, on resize, and when the browser tab becomes visible again.

**Switching Annual/Quarterly alone does not count as comparing.** It counts only if two periods are then on screen together.

**These goals show what was visible, not what the visitor understood.** `periods_compared` is not proof that someone compared the numbers or finished a task.

## 8. Known limits

| Limit | Impact |
|---|---|
| On a desktop, all periods fit on screen. | `periods_compared` is sent almost as soon as the table opens. Do not use it alone to judge success. |
| On a phone, the table starts below the screen. | `statement_opened` waits until the visitor scrolls figures into view. |
| On a phone 390 pixels wide, only one year fits in Annual, but two quarters fit in Quarterly. | Switching to Quarterly can lead to `periods_compared` once the table is on screen. |
| On a 320-pixel phone, only one period fits. | `periods_compared` is never sent there. |
| Goals are not checked again if something covering the table disappears without scrolling, resizing, or the tab becoming visible. | A goal can be sent late, or not at all. |
| The last batch may be lost if the tab closes before the server replies. | The page cannot confirm it. The API's quality checks then mark the session incomplete, or close it as `timeout` if `session_end` never arrives. |
| F03 resets on each reload. | A test with reloads meets F03 once per page load. |
| F03 applies only to clicks. | Visitors who use only arrow keys never meet it. |
| Any program-controlled browser that sets the exact object can turn F03 on. | It is a test switch, not a security control. |
| The built code contains the names `__veridaneRun`, `__veridaneBehavior`, and `first_tab_click`. | Anyone reading the code can see these test hooks exist. It has no scenario or persona names. |
| Only one browser tab per session is supported. | Two tabs would break the sequence numbers. |
| Accessibility has been checked by automated scans only. | A person has not reviewed it. |
