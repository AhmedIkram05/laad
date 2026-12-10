> **Historical snapshot — not current state.** Audit dated 2026-12-03; several findings (e.g. seeded admin/admin, default JWT secret) describe code that has since been fixed. Retained as a record; see README.md for current state.

# Audit 05 — Frontend

## Summary

| Severity | Count |
| -------- | ----- |
| Critical | 2 |
| High | 11 |
| Medium | 19 |
| Low | 16 |
| Nit | 3 |
| **Total** | **51** |

Scope reviewed in full: `src/App.jsx`, `src/main.jsx`, `src/api/api.js`, `src/auth/**`, `src/components/**` (incl. `ui/*`), `src/hooks/useAnomalyList.js`, `src/layouts/MainLayout.jsx`, `src/pages/**`, `src/providers/**`, `src/lib/**`, all build/runtime config (`vite.config.js`, `vitest.config.js`, `eslint.config.js`, `playwright.config.cjs`, `nginx.conf`, `Dockerfile`, `index.html`, `src/index.css`), and the `src/test/**` suite. Backend auth/anomaly contracts were checked to validate frontend assumptions.

---

## Findings

### [CRITICAL] F-01 — Anomaly detail can silently display a different anomaly's analysis

- **Location:** `frontend/src/pages/AnomalyData.jsx:58`
- **Category:** correctness
- **Severity:** Critical
- **Evidence:**

```js
const analysis = analysisRes.data.find(
  (item) => item.Anomaly === anomaly_type
) || analysisRes.data[0];   // falls back to an unrelated anomaly
...
const matchedAnomaly = anomaliesRes.data.find(
  (a) => a.anomaly_type === anomaly_type
);
```

- **Impact:** The route `/data/:anomaly_type` carries only the *type* (A1–A7), not the anomaly `id` or `atm_id` the operator clicked (`AnomalyCard.jsx:66`). When several anomalies share a type (one per ATM), `find` returns the first match and `|| data[0]` returns an entirely different type if no match exists. The page then renders that row's root cause / recommended action / ATM id. An operator can apply the wrong remediation to the wrong ATM — a silent misdiagnosis.
- **Fix:** Make the route carry the record identity (`/data/:id` or `/data/:anomaly_type?atm_id=...`), pass both from `AnomalyCard`, and have `fetchDetailedAnalysis`/`fetchAnomalies` select by `id`/`atm_id`. Remove the `|| analysisRes.data[0]` fallback and render an explicit "no data for this anomaly" state instead.

### [CRITICAL] F-02 — Anomaly list is silently truncated at 200 rows while the UI presents a complete count and pagination

- **Location:** `frontend/src/api/api.js:79` (with `frontend/src/hooks/useAnomalyList.js:164`)
- **Category:** correctness
- **Severity:** Critical
- **Evidence:**

```js
params.append('sort_by', sort_by);
params.append('limit', ANOMALY_LIST_LIMIT);   // 200, hard-coded
...
const totalCount = filtered.length;           // only the fetched 200
const totalPages = Math.ceil(totalCount / ITEMS_PER_PAGE);
```

- **Impact:** `fetchAnomalies` always requests `limit=200`; the backend returns at most 200 rows and the UI never uses `offset` or a server total. The header "N matching anomalies", the page count and the search (client-side only) describe only the first 200 rows. On a busy system an operator can believe there are 200 anomalies / 10 pages when there are thousands, and older anomalies are invisible.
- **Fix:** Either page server-side (`offset` = `(page-1)*20`, show server `total`) or raise/remove the cap and show an explicit "showing first 200 of N" banner using a server total. At minimum, surface truncation in the UI.

---

### [HIGH] F-03 — JWT persisted in `localStorage` (XSS credential theft)

- **Location:** `frontend/src/auth/AuthProvider.jsx:16`, `:55`; `frontend/src/api/api.js:9`
- **Category:** security
- **Severity:** High
- **Evidence:**

```js
const [token, setToken] = useState(() => localStorage.getItem("jwt") || null);
...
if (newToken) localStorage.setItem("jwt", newToken);
...
const token = localStorage.getItem("jwt");
return token ? { Authorization: `Bearer ${token}` } : {};
```

- **Impact:** The backend already sets an `HttpOnly` cookie (`backend/src/auth/auth_router.py:89-98`) as the primary credential. Storing the same JWT in `localStorage` means any XSS or malicious third-party script can read and exfiltrate a long-lived (8h) bearer token. It is redundant with the cookie and strictly increases blast radius.
- **Fix:** Stop persisting the token; rely on the `HttpOnly` cookie (`credentials: "include"`). If the body token must remain for compatibility, keep it in memory only. Add a CSP (see F-30).

### [HIGH] F-04 — Expired/invalid sessions are never handled globally; 401s only surface as strings

- **Location:** `frontend/src/api/api.js:53`
- **Category:** reliability / security
- **Severity:** High
- **Evidence:**

```js
if (res.status === 401) {
  throw new Error("Session expired, please log in again.");
}
```

- **Impact:** Nothing clears the stored token, updates `AuthProvider`, or redirects to `/login`. After the 8h token/cookie expires, the app keeps rendering the authenticated shell while every fetch fails with a toast. Requests that bypass the helper (AdminSettings, Analytics) have no 401 handling at all. Users are stranded until they manually log out.
- **Fix:** Centralise 401 handling in `request()` (and a shared fetch wrapper) to clear auth state and navigate to `/login` with a `from` redirect. Prefer a custom error carrying `status` so callers can distinguish 401/403/404/429.

### [HIGH] F-05 — Failed logout leaves a valid HttpOnly cookie; the user is silently logged back in

- **Location:** `frontend/src/auth/AuthProvider.jsx:60`
- **Category:** security / reliability
- **Severity:** High
- **Evidence:**

```js
const logout = async () => {
  try {
    await fetch(`${API_BASE_URL}/auth/logout`, { method: "POST", credentials: "include", ... });
  } catch {
    // Clear local state even if the server call fails
  }
  localStorage.removeItem("jwt");
  setToken(null);
  setUser(null);
};
```

- **Impact:** `logout` ignores the response status and swallows network errors. The HttpOnly cookie can only be cleared by the server; if `/auth/logout` fails (offline, 5xx, blocked), the cookie survives. On the next mount `/auth/me` authenticates via the cookie and the user is logged back in despite pressing "Log Out" — a security issue on shared machines.
- **Fix:** Check `res.ok`/`res.status`; if the server call fails, tell the user logout did not complete. Optionally add a client-side session marker so a dead `logout` does not silently restore the session.

### [HIGH] F-06 — AdminSettings bypasses the API helper and sends `Authorization: Bearer null`

- **Location:** `frontend/src/pages/AdminSettings.jsx:46` (and `:59, :80, :96, :116, :135, :159, :182, :212`)
- **Category:** correctness / security
- **Severity:** High
- **Evidence:**

```js
const { token: jwt } = useAuth();
...
const res = await fetch("/api/admin/retention", {
  headers: { Authorization: `Bearer ${jwt}` },
});
```

- **Impact:** The app supports cookie-only sessions (`AuthProvider` calls `/auth/me` without an `Authorization` header when no local token exists). In that state `jwt` is `null`, so the header becomes the literal string `Bearer null`. The backend's `get_current_user` treats the header as a present-but-invalid token and does not fall back to the cookie → every admin call returns 401. These direct fetches also have no timeout, no abort and no shared 401 handling.
- **Fix:** Use a shared `request`/`getAuthHeaders()` helper that omits the header when no token exists and relies on `credentials: "include"`. Add timeout + abort support.

### [HIGH] F-07 — Anomaly detail cannot resolve completed anomalies (fetches with `is_active=1`)

- **Location:** `frontend/src/pages/AnomalyData.jsx:55`
- **Category:** correctness
- **Severity:** High
- **Evidence:**

```js
const [analysisRes, anomaliesRes] = await Promise.all([
  fetchDetailedAnalysis(anomaly_type),
  fetchAnomalies(),   // defaults: is_active = 1 (active only), limit 200
]);
```

- **Impact:** Opening an anomaly from the Completed page (`is_active=0`) calls `fetchAnomalies()` with the default `is_active=1`, so `matchedAnomaly` is never found. `dbAnomaly` stays `null`, which means Star/Complete do nothing, correlation id disappears, and DB-only fields (confidence, sources, detection source) silently fall back. The same happens for any anomaly outside the first 200 rows.
- **Fix:** Fetch by identity (`/api/anomalies/{id}` or pass `is_active`/`atm_id`/`offset`), or add a dedicated detail endpoint. Do not rely on a filtered list scan.

### [HIGH] F-08 — Mobile layout is unusable: fixed 240px sidebar plus `ml-60` on a 390px viewport

- **Location:** `frontend/src/layouts/MainLayout.jsx:23`; `frontend/src/components/Sidebar.jsx:43`
- **Category:** a11y / performance (responsive UI)
- **Severity:** High
- **Evidence:**

```jsx
<main className={`flex-1 transition-all duration-200 ${collapsed ? "ml-16" : "ml-60"}`}>
...
<aside className={cn("... fixed left-0 top-0 z-50 ...", collapsed ? "w-16" : "w-60")}>
```

- **Impact:** On a 390px phone the sidebar is 240px and the content is offset another 240px, leaving ~150px (minus 48px padding ≈ 100px) for the page. The default `collapsed=false` means every mobile user lands on a broken layout. `e2e/mobile.spec.cjs` only asserts `body` is visible, so it does not catch this.
- **Fix:** Add a mobile breakpoint: hidden/overlay drawer under `md`, content `ml-0` when the sidebar is an overlay, and only apply `ml-60/ml-16` at `md+`. Alternatively default `collapsed` to true on small viewports.

### [HIGH] F-09 — No error boundary; corrupt sidebar preference crashes the whole app

- **Location:** `frontend/src/layouts/MainLayout.jsx:9`; `frontend/src/main.jsx:8`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```js
const stored = localStorage.getItem("sidebar-collapsed");
return stored ? JSON.parse(stored) : false;
```

```jsx
createRoot(document.getElementById('root')).render(<StrictMode>...)
```

- **Impact:** `JSON.parse` runs during render. Any corrupt value (legacy string, truncated write, user edit) throws and, with no `ErrorBoundary` anywhere in `main.jsx`/`App.jsx`, React unmounts the tree → permanent white screen with no recovery. The same applies to any render-time bug in a page/chart.
- **Fix:** Wrap `App` in an error boundary that renders a recoverable fallback; guard the preference parse (`try/catch`, or store a plain `"1"`/`"0"`). Apply the same guard to RAG storage parsing.

### [HIGH] F-10 — Public Signup page is non-functional in the default deployment

- **Location:** `frontend/src/pages/Signup.jsx:36`; `frontend/src/App.jsx:26`
- **Category:** correctness / security
- **Severity:** High
- **Evidence:**

```js
const res = await fetch("/auth/register", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ username, password }),
});
```

- **Impact:** `/signup` is publicly routable, but `backend/src/auth/auth_router.py` requires an admin session for `/auth/register` unless `ALLOW_OPEN_REGISTRATION=true`, which no compose/terraform config sets. Every self-service signup therefore returns 401/403 and shows "Registration failed". Conversely, enabling open registration exposes unauthenticated account creation without an invite/approval step.
- **Fix:** Decide the product behaviour. If registration is admin-only, remove the public Signup route/links (create users only in Admin Settings). If self-service is intended, set/handle the flag server-side and show the correct error state.

### [HIGH] F-11 — nginx's 60s proxy timeout is shorter than the 90s RAG client timeout

- **Location:** `frontend/nginx.conf:28`; `frontend/src/api/api.js:15`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```nginx
location /api/rag {
    proxy_pass http://backend:8000;
    # no proxy_read_timeout; nginx default is 60s
}
```

```js
const RAG_TIMEOUT_MS = 90000;
```

- **Impact:** Long diagnostic queries that the client is willing to wait 90s for are cut off by nginx at 60s with a 504, producing a generic "Request failed: 504" even though the backend may still complete. This contradicts the deliberate 90s client budget.
- **Fix:** Set `proxy_read_timeout 100s;` and `proxy_send_timeout 100s;` (and `proxy_connect_timeout`) on `/api/rag`, or lower `RAG_TIMEOUT_MS` to match.

### [HIGH] F-12 — Analytics polling has no per-request timeout; one hung request freezes polling forever

- **Location:** `frontend/src/pages/Analytics.jsx:225`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```js
const [realtimeRes, eventsRes, metricsRes, metricsListRes] = await Promise.all([
  fetch(`/api/insights/stats/realtime?hours=${timeRange.value}`, { headers: getAuthHeaders(), signal: controller.signal }),
  ...
]);
```

- **Impact:** These are raw `fetch` calls with no timeout (only a cleanup abort). If any request hangs, `inFlight` remains `true`, so every subsequent 5s tick is skipped and the loading skeletons never resolve — the analytics page stays frozen until a reload. `Promise.all` also means one failing endpoint blocks all four.
- **Fix:** Route these through a shared `request()` with a timeout (or add `AbortSignal.timeout`), and use `Promise.allSettled` so one bad endpoint does not stall the rest.

### [HIGH] F-13 — `/auth/me` has no timeout; a hung auth check leaves a blank app

- **Location:** `frontend/src/auth/AuthProvider.jsx:26`
- **Category:** reliability
- **Severity:** High
- **Evidence:**

```js
const res = await fetch(`${API_BASE_URL}/auth/me`, {
  credentials: "include",
  ...(token ? { headers: { Authorization: `Bearer ${token}` } } : {}),
});
```

- **Impact:** `loading` starts `true`, and `ProtectedRoute`/`AdminRoute` return `null` while loading. There is no timeout or abort on this fetch, so if the backend is slow or the connection hangs, the user sees an indefinite blank screen with no way forward.
- **Fix:** Add a short timeout (e.g., 10s) and treat timeout as unauthenticated; render a spinner/fallback rather than `null` while loading.

---

### [MEDIUM] F-14 — RAG history pagination counter is not reset when the tab re-fetches page 1

- **Location:** `frontend/src/pages/DiagnosticAssistant.jsx:254` and `:407`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```js
useEffect(() => {
  if (activeTab === "history") {
    queueMicrotask(() => fetchHistory(1));   // does not reset historyPage
  }
}, [activeTab, fetchHistory]);
...
const nextPage = historyPage + 1;
setHistoryPage(nextPage);
fetchHistory(nextPage);
```

- **Impact:** Load pages up to 3, switch to Chat and back to History: `fetchHistory(1)` replaces the list with page 1 but `historyPage` remains 3. "Load More" then requests page 4 (offset 60) and appends it to a page-1 list → duplicated/gapped history.
- **Fix:** `setHistoryPage(1)` inside the `activeTab === "history"` effect (or inside `fetchHistory` when `page === 1`).

### [MEDIUM] F-15 — Chat history is persisted globally in localStorage and survives logout (cross-user leak)

- **Location:** `frontend/src/providers/RAGProvider.jsx:13`
- **Category:** security / privacy
- **Severity:** Medium
- **Evidence:**

```js
const STORAGE_KEYS = { messages: "rag_messages", input: "rag_input", activeTab: "rag_active_tab" };
...
const [messages, setMessagesState] = useState(() => loadFromStorage(STORAGE_KEYS.messages, [INITIAL_MESSAGE]));
```

- **Impact:** Diagnostic answers can contain ATM ids, log excerpts and operational details. They are written to `localStorage` under a global key, and `AuthProvider.logout` does not clear `rag_*`. On a shared workstation the next user sees the previous user's conversation.
- **Fix:** Clear `rag_*` keys on logout, and/or scope the key to the username (`rag_messages:<username>`). Consider keeping diagnostic content in memory only.

### [MEDIUM] F-16 — Analytics poll runs 4 requests every 5s (including static metric list) and has a stale-closure dependency

- **Location:** `frontend/src/pages/Analytics.jsx:288` and `:295`
- **Category:** performance / correctness
- **Severity:** Medium
- **Evidence:**

```js
intervalRef.current = setInterval(() => loadData(true), 5000);
...
}, [timeRange, selectedEventSources, selectedMetricSources, selectedMetrics.length, refreshKey]);
```

- **Impact:** 48 requests/min per open tab, one of which (`/api/insights/metrics/list`) is effectively static and need not be polled. Using `selectedMetrics.length` instead of the array means the effect's closure can hold stale metric contents; the `if (... selectedMetrics.length === 0) setSelectedMetrics(...)` re-seeds default metrics with stale state. This is precisely the kind of dependency the app's own lint setup does not fail on (see F-31).
- **Fix:** Poll only the changing endpoints at a longer interval (e.g., 15–30s), stop when `document.hidden`, fetch the metric list once, and include `selectedMetrics` in the deps (or use a ref/functional update).

### [MEDIUM] F-17 — Changing sort/entity/type/severity/detector does not reset pagination

- **Location:** `frontend/src/hooks/useAnomalyList.js:175`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```js
const clearFilters = () => { ... setSortBy("score"); setCurrentPage(1); };
...
<AnomalyListFilters onSortChange={list.setSortBy} onEntityChange={list.handleEntityChange} ... />
```

- **Impact:** Only the search handler and `clearFilters` reset `currentPage`. Change a filter while on page 3 and `safePage` clamps the *display* to page 1, but `currentPage` remains 3; when the result set later grows again the list jumps back to page 3 unexpectedly. `AnomalyListPagePageReset.test.jsx` only covers the shrink case, not this stale counter.
- **Fix:** Wrap each filter setter to also `setCurrentPage(1)` (e.g., a single `updateFilter` helper).

### [MEDIUM] F-18 — Severity filter cannot select `LOW`

- **Location:** `frontend/src/components/AnomalyListFilters.jsx:98`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```jsx
<SelectItem value="all">All Severities</SelectItem>
<SelectItem value="CRITICAL">CRITICAL</SelectItem>
<SelectItem value="HIGH">HIGH</SelectItem>
<SelectItem value="MAJOR">MAJOR</SelectItem>
{/* LOW missing */}
```

- **Impact:** The backend accepts `severity=LOW` and anomaly records use `LOW` (`AnomalyCard.jsx:11`, `AnomalyData.jsx:17`), but operators cannot filter to low-severity items from the UI.
- **Fix:** Add `<SelectItem value="LOW">LOW</SelectItem>` (and keep the list driven by one shared severity constant).

### [MEDIUM] F-19 — Analytics filter/remove controls are non-semantic clickable `<div>`s

- **Location:** `frontend/src/pages/Analytics.jsx:478` and `:555`
- **Category:** a11y
- **Severity:** Medium
- **Evidence:**

```jsx
<Badge variant={...} className="cursor-pointer text-xs" onClick={() => { ... }}>
...
<Badge variant="secondary" className="text-xs cursor-pointer" onClick={() => setSelectedMetrics(...)}>
```

- **Impact:** `Badge` renders a `<div>`. These controls are not focusable, have no `role`/`aria-pressed`, and cannot be operated by keyboard or screen reader. Source toggles and metric removal are therefore inaccessible.
- **Fix:** Render actual `<button type="button" aria-pressed={...}>` (or pass `asChild` to `Button`) for interactive badges.

### [MEDIUM] F-20 — Collapsed sidebar nav buttons have no accessible name

- **Location:** `frontend/src/components/Sidebar.jsx:81` (and `:110`)
- **Category:** a11y
- **Severity:** Medium
- **Evidence:**

```jsx
<item.icon className="w-5 h-5 shrink-0" />
{!collapsed && (<span className="truncate">{item.label}</span>)}
```

- **Impact:** When collapsed, each button contains only an SVG with no text and no `aria-label`; "Log Out" and "Admin Settings" are likewise icon-only. Screen readers announce unnamed buttons.
- **Fix:** Always set `aria-label={item.label}` (and `aria-label="Log out"`, `aria-label="Admin settings"`) on the buttons, independent of the visible text.

### [MEDIUM] F-21 — Global search input has no programmatic label

- **Location:** `frontend/src/components/SearchBar.jsx:22`
- **Category:** a11y
- **Severity:** Medium
- **Evidence:**

```jsx
<Input
  type="text"
  placeholder="Search anomalies, ATMs, servers, types, severities..."
  value={query}
  onChange={handleChange}
  className="pl-9 pr-9"
/>
```

- **Impact:** Placeholder-only inputs are not reliably announced as labelled fields and disappear on input. Screen-reader users get no accessible name for the primary search control.
- **Fix:** Add `aria-label="Search anomalies"` or a visually hidden `<label htmlFor>`.

### [MEDIUM] F-22 — Diagnostic chat input is unlabelled and example prompts do not send

- **Location:** `frontend/src/pages/DiagnosticAssistant.jsx:353` and `:371`
- **Category:** a11y / correctness
- **Severity:** Medium
- **Evidence:**

```jsx
<Button ... onClick={() => setInput(q.text)}> ... </Button>
...
<Input value={input} onChange={(e) => setInput(e.target.value)}
  placeholder="Ask about ATM errors, anomalies, or troubleshooting..." ... />
```

- **Impact:** The message input has no accessible name. Clicking a "Try asking about" example only populates the box without submitting, which reads as a broken action (the user must click Send separately).
- **Fix:** Add an `aria-label` (or `<label className="sr-only">`) to the input; call `submitQuery(q.text)` from the example buttons (or clearly label them as "fill input").

### [MEDIUM] F-23 — Two competing theme systems; stored theme is ignored and `lib/theme.ts` is dead code

- **Location:** `frontend/src/providers/ThemeProvider.jsx:6`; `frontend/src/lib/theme.ts:16`
- **Category:** standards / correctness
- **Severity:** Medium
- **Evidence:**

```js
const [theme, setThemeState] = useState(() => {
  if (typeof window === "undefined") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
});
```

```ts
export function initializeTheme(): "light" | "dark" { const stored = getStoredTheme(); ... }
```

- **Impact:** `initializeTheme`/`setStoredTheme`/`getStoredTheme`/`getSystemTheme` are never imported by the app. `ThemeProvider` never reads the `theme` localStorage key and exposes no setter, so a stored preference (written by tests or a future UI) is ignored, and there is no way to toggle the theme. The two mechanisms can disagree.
- **Fix:** Use `lib/theme.ts` from `ThemeProvider` (initialize from stored/system, persist on change) and expose `setTheme`; delete whichever layer is not kept.

### [MEDIUM] F-24 — API errors lose HTTP status; all 404s are reported with a RAG-specific message

- **Location:** `frontend/src/api/api.js:49`
- **Category:** correctness
- **Severity:** Medium
- **Evidence:**

```js
if (!res.ok) {
  if (res.status === 404) {
    throw new Error("No relevant logs found. Try rephrasing your query.");
  }
  ...
  throw new Error(`Request failed: ${res.status}`);
}
```

- **Impact:** A 404 from `/api/anomalies`, `/api/analysis/detailed`, `/api/admin/...`, etc. is reported as a RAG query problem. All callers receive an `Error` with no `status` field, so UI cannot distinguish "not found" from "unauthorized"/"server error", and response bodies (`detail`) are discarded.
- **Fix:** Attach `status`/`body` to a custom error class, use endpoint-appropriate messages, and let callers map them.

### [MEDIUM] F-25 — RAG query cannot be cancelled; state updates after navigation

- **Location:** `frontend/src/providers/RAGProvider.jsx:86` (`queryRAG` has no signal)
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```js
const response = await queryRAG(queryText, null, 10, true);
...
persistMessages((prev) => [...prev, assistantMsg]);
...
} finally {
  loadingRef.current = false;
  setLoading(false);
}
```

- **Impact:** `queryRAG` (90s timeout) accepts no `AbortSignal`, and the provider's unmount cleanup only resets `loadingRef`. If the user navigates away or logs out mid-query, the response still calls `setLoading`/`persistMessages`, and the answer is written to the global localStorage store after the session ended.
- **Fix:** Thread an `AbortSignal` through `queryRAG`/`request`, abort on unmount, and ignore the result if aborted.

### [MEDIUM] F-26 — Anomaly detail couples the two fetches with `Promise.all` and never cancels on unmount

- **Location:** `frontend/src/pages/AnomalyData.jsx:53`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```js
const [analysisRes, anomaliesRes] = await Promise.all([
  fetchDetailedAnalysis(anomaly_type),
  fetchAnomalies(),
]);
...
} finally {
  setLoaded(true);   // runs after unmount too
}
```

- **Impact:** If either request fails, both results are discarded, so a successfully loaded analysis is hidden because the unrelated anomaly list failed. There is no `cancelled`/abort guard, so `setData`/`setLoaded` can run after the component unmounts (e.g., fast back navigation).
- **Fix:** Use `Promise.allSettled` to render whichever half succeeded, and add an `AbortController`/`cancelled` flag in the effect cleanup.

### [MEDIUM] F-27 — AdminSettings loads and mutations have no cancellation/timeout; hung requests disable the UI

- **Location:** `frontend/src/pages/AdminSettings.jsx:91` (and all direct `fetch` calls)
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```js
const loadIngestionErrors = async (page) => {
  setIngestionLoading(true);
  try {
    const res = await fetch(`/api/admin/ingestion-errors?...`, { headers: ... });
    ...
  } finally {
    setIngestionLoading(false);
  }
};
```

- **Impact:** `loadIngestionErrors` has no abort/cancelled guard (the mount effect has one, this handler does not) and no timeout. "Refresh"/"Load page" can update state after unmount; a hung request leaves the button/spinner disabled indefinitely. Mutations have the same issue.
- **Fix:** Use a shared request helper with timeout and an `AbortController` tied to unmount; guard `setState` after unmount.

### [MEDIUM] F-28 — Login reports every failure as "invalid credentials" and does not redirect signed-in users away

- **Location:** `frontend/src/pages/Login.jsx:41`
- **Category:** correctness / UX
- **Severity:** Medium
- **Evidence:**

```js
if (!res.ok) { throw new Error("Invalid credentials"); }
...
} catch {
  toast.error("Login failed. Please check your credentials.");
}
```

- **Impact:** Network outages, 429 rate limiting (backend has a login limiter) and 5xx are all shown as "check your credentials", sending users to re-enter a password that may be correct. Also, an already-authenticated user visiting `/login` still sees the form.
- **Fix:** Branch on `res.status` (401 vs 429 vs other) and network errors with distinct messages. Redirect authenticated users to `/dashboard`.

### [MEDIUM] F-29 — Docker build context has no `.dockerignore`; host `node_modules` overwrite the container install

- **Location:** `frontend/Dockerfile:17`
- **Category:** reliability
- **Severity:** Medium
- **Evidence:**

```dockerfile
COPY package.json package-lock.json ./
RUN npm ci
COPY . ./
RUN npm run build
```

- **Impact:** Compose builds with `context: ./frontend` (`docker-compose.yml:349`), but only the repo-root `.dockerignore` exists, which is not applied to this context. `COPY . ./` copies the host `node_modules` (macOS binaries), `dist`, `coverage`, `.DS_Store` and `test-results` over the Linux `npm ci` result. This can break native/optional deps, bloats the image and leaks local artifacts into the image.
- **Fix:** Add `frontend/.dockerignore` (`node_modules`, `dist`, `coverage`, `test-results`, `playwright-report`, `.DS_Store`, `.env*`).

### [MEDIUM] F-30 — nginx serves the SPA with no security headers

- **Location:** `frontend/nginx.conf:12`
- **Category:** security
- **Severity:** Medium
- **Evidence:**

```nginx
server {
    listen 80;
    server_name localhost;
    root /usr/share/nginx/html;
    # no add_header Content-Security-Policy / X-Frame-Options / HSTS
}
```

- **Impact:** No CSP (important given the localStorage token in F-03), no `X-Frame-Options`/`frame-ancestors` (clickjacking), no `X-Content-Type-Options`, no HSTS. Combined with the external Google Fonts `@import`, adding a CSP later is harder.
- **Fix:** Add `Content-Security-Policy` (self + fonts host), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, and `Strict-Transport-Security` at the TLS layer.

### [MEDIUM] F-31 — ESLint skips TypeScript-ish files and hides unused uppercase imports

- **Location:** `frontend/eslint.config.js:10`
- **Category:** standards
- **Severity:** Medium
- **Evidence:**

```js
files: ['**/*.{js,jsx}'],
...
rules: { 'no-unused-vars': ['error', { varsIgnorePattern: '^[A-Z_]' }] },
```

- **Impact:** `src/lib/utils.ts` and `src/lib/theme.ts` are never linted (no TS parser/config). `varsIgnorePattern: '^[A-Z_]'` suppresses unused-variable errors for PascalCase/underscore names, which is exactly how unused component imports and constants are usually written (e.g., unused Radix imports), so dead imports slip through. `react-hooks/exhaustive-deps` is a warning, and `npm run lint` succeeds with warnings — the Analytics stale dep (F-16) is not caught.
- **Fix:** Add `typescript-eslint` for `.ts/.tsx`, drop the broad ignore pattern (or scope it narrowly), and run lint with `--max-warnings=0`.

### [MEDIUM] F-32 — Coverage has no thresholds, so the suite can regress silently

- **Location:** `frontend/vitest.config.js:31`
- **Category:** test-gap
- **Severity:** Medium
- **Evidence:**

```js
coverage: {
  provider: "v8",
  reporter: ["text", "text-summary", "lcov"],
  include: ["src/**"],
  exclude: ["src/test/**", "src/main.jsx"],
}
```

- **Impact:** No `thresholds` block. A PR can drop coverage (or add an entirely untested page) and still pass CI. The high reported coverage also includes branch-heavy "coverage" tests that miss the real failure modes listed below (F-34–F-37).
- **Fix:** Add `thresholds` (statements/branches/functions/lines) and exclude config/assets from the report. Treat coverage as a floor, not a goal.

---

### [LOW] F-33 — RAG localStorage shape is trusted; a valid-JSON non-array crashes the Diagnostic page

- **Location:** `frontend/src/providers/RAGProvider.jsx:20`
- **Category:** reliability
- **Severity:** Low
- **Evidence:**

```js
function loadFromStorage(key, fallback) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch { return fallback; }
}
```

- **Impact:** A stored value like `{}` or `"x"` is valid JSON and is returned as `messages`. Later `next.slice(...)` (persistMessages) or `messages.map(...)` (DiagnosticAssistant) throws. Only malformed JSON is handled.
- **Fix:** Validate shape (`Array.isArray`, object checks) per key and fall back when invalid.

### [LOW] F-34 — `fetchEntities` contract test asserts the wrong response shape

- **Location:** `frontend/src/test/api/api.test.js:68`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```js
global.fetch = vi.fn().mockResolvedValue({
  ok: true,
  json: () => Promise.resolve([{ id: "ATM-001" }]),
});
...
expect(result).toEqual([{ id: "ATM-001" }]);
```

- **Impact:** The real endpoint returns `{ entities: [...] }` (`backend/src/analytics/analytics_router.py:502`), and `useAnomalyList` reads `data.entities`. The test passes only because it mocks an array, giving false confidence in the contract.
- **Fix:** Mock `{ entities: [...] }` and assert the unwrapped list.

### [LOW] F-35 — "Redirects root to /dashboard" test renders Dashboard directly, not the router

- **Location:** `frontend/src/test/components/App.test.jsx:35`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```js
const { default: Dashboard } = await import("../../pages/Dashboard");
render(<MemoryRouter initialEntries={["/dashboard"]}><Dashboard /></MemoryRouter>);
```

- **Impact:** The test never mounts `App`, so the `/` → `/dashboard` `<Navigate>` and the ProtectedRoute gate are untested. It would pass even if the redirect were removed.
- **Fix:** Render `<App />` at `/` with a mocked `/auth/me` and assert the dashboard heading.

### [LOW] F-36 — Auth routing test only asserts a fetch call, not the redirect

- **Location:** `frontend/src/test/components/AppRoutes.test.jsx:55`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:**

```js
await waitFor(() => {
  expect(global.fetch).toHaveBeenCalledWith(
    expect.stringContaining("/auth/me"),
    expect.anything()
  );
}, { timeout: 5000 });
```

- **Impact:** The test named "redirects root to dashboard for authenticated user" would pass if `ProtectedRoute` rendered nothing or the dashboard failed. It does not assert the final URL or rendered content.
- **Fix:** Assert `window.location.pathname === "/dashboard"` and that the dashboard heading is visible.

### [LOW] F-37 — Missing tests for the highest-risk paths

- **Location:** `frontend/src/test/pages/AnomalyDataCoverage.test.jsx:734`, `frontend/src/test/pages/Signup.test.jsx:1`, `frontend/src/test/auth/AuthProviderActions.test.jsx:81`
- **Category:** test-gap
- **Severity:** Low
- **Evidence:** The suite never exercises: a detail page opened for a completed anomaly (`is_active=0`), a type with no exact analysis match (the `data[0]` fallback), signup receiving 401/403 from the admin-only `/auth/register`, a failed `/auth/logout` leaving the cookie, AdminSettings with `jwt === null`, or the mobile layout width. The "coverage" files test branches but not these failure modes.
- **Impact:** Exactly the bugs in F-01, F-05, F-06, F-07, F-08, F-10 have no regression protection.
- **Fix:** Add the six named cases; assert observable outcomes (redirect, rendered ATM id, no-op disabled buttons, error text), not just "fetch was called".

### [LOW] F-38 — Dead API exports and a dead date helper

- **Location:** `frontend/src/api/api.js:126`, `:154`, `:164`; `frontend/src/lib/utils.ts:46`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```js
export const fetchMetrics = (...) => request(...);
export const submitRAGFeedback = (...) => request(...);
export const getRAGStats = () => request("/api/rag/stats");
export function formatUKDate(...) { ... }
```

- **Impact:** None of these are imported by application code (only by tests, if at all). Dead code increases API surface and maintenance cost.
- **Fix:** Delete unused exports (or wire them up if the features are intended).

### [LOW] F-39 — `console.error` left in production paths

- **Location:** `frontend/src/hooks/useAnomalyList.js:78`; `frontend/src/pages/AnomalyData.jsx:35,46,73`; `frontend/src/pages/Analytics.jsx:276`; `frontend/src/pages/AdminSettings.jsx:53,68,87,105`; `frontend/src/pages/DiagnosticAssistant.jsx:244`
- **Category:** standards
- **Severity:** Low
- **Evidence:**

```js
} catch (err) {
  setFetchError(true);
  console.error("Failed to fetch anomalies.", err);
}
```

- **Impact:** Console noise in production, and error objects can include response details; no structured/correlated logging. Also inconsistent error UX (some paths toast, some only log).
- **Fix:** Route errors through a small logger/toast helper, or gate verbose logging behind `import.meta.env.DEV`.

### [LOW] F-40 — Google Fonts loaded at runtime from a third-party origin

- **Location:** `frontend/src/index.css:1`
- **Category:** performance / security
- **Severity:** Low
- **Evidence:**

```css
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');
```

- **Impact:** First paint depends on a third-party request (privacy leak of client IP/Referer, render delay, failures in air-gapped/regulatory environments), and it complicates any CSP.
- **Fix:** Self-host the two fonts (or use system fonts) and remove the external `@import`.

### [LOW] F-41 — `navigate(-1)` can exit the app or loop on deep links

- **Location:** `frontend/src/components/BackButton.jsx:9`
- **Category:** correctness / UX
- **Severity:** Low
- **Evidence:**

```jsx
<button onClick={() => navigate(-1)} ...>
```

- **Impact:** If `/data/A1` is opened directly (bookmark, refresh), history may have no in-app previous entry, so Back leaves the SPA or does nothing. There is no fallback destination.
- **Fix:** `navigate(-1)` only when `window.history.state?.idx > 0`, else `navigate("/dashboard")`.

### [LOW] F-42 — ProtectedRoute/AdminRoute render `null` while loading and drop the intended destination

- **Location:** `frontend/src/components/ProtectedRoute.jsx:16`; `frontend/src/components/AdminRoute.jsx:16`; `frontend/src/components/ProtectedRoute.jsx:17`
- **Category:** a11y / UX
- **Severity:** Low
- **Evidence:**

```jsx
if (loading) return null;
if (!user) return <Navigate to="/login" />;
```

- **Impact:** Blank white screen during the auth check (worse with F-13), and `Navigate` to `/login` does not carry the attempted path, so users always land on `/dashboard` after login instead of where they were going.
- **Fix:** Render a loading skeleton/spinner; pass `state={{ from: location.pathname }}` and honour it after login.

### [LOW] F-43 — Query params are double-encoded

- **Location:** `frontend/src/api/api.js:89`
- **Category:** correctness
- **Severity:** Low
- **Evidence:**

```js
if (detection_source) {
  params.append('detection_source', encodeURIComponent(detection_source));
}
```

- **Impact:** `URLSearchParams.append` already percent-encodes; wrapping values in `encodeURIComponent` double-encodes any value containing spaces/specials (e.g., a future free-text `atm_id`), so the backend receives a literal `%20`.
- **Fix:** Append raw values; let `URLSearchParams` encode.

### [LOW] F-44 — Deselecting all event sources sends an empty `sources=` and shows all data

- **Location:** `frontend/src/pages/Analytics.jsx:228`
- **Category:** correctness
- **Severity:** Low
- **Evidence:**

```js
fetch(`/api/insights/events?hours=${timeRange.value}&bucket_minutes=${timeRange.bucket}&sources=${selectedEventSources.join(",")}`, ...)
```

- **Impact:** When the user toggles every source off, `sources=` is sent. The backend treats an empty `sources` as "no filter" and returns all sources, while the chart has zero datasets — confusing and inconsistent with the visible filter state.
- **Fix:** Prevent deselecting the last source, or send an explicit "none" sentinel / short-circuit to an empty chart.

### [LOW] F-45 — RAGProvider cannot abort an in-flight query and writes after unmount

- **Location:** `frontend/src/providers/RAGProvider.jsx:123`
- **Category:** reliability
- **Severity:** Low
- **Evidence:**

```js
useEffect(() => {
  return () => {
    loadingRef.current = false;
  };
}, []);
```

- **Impact:** Cleanup does not abort the `queryRAG` promise nor prevent its `setLoading`/`persistMessages` calls, so navigating away contaminates the persisted history (overlaps F-25).
- **Fix:** Use the same abort mechanism as F-25 and skip state writes when unmounted.

### [LOW] F-46 — Sidebar never marks `/data/:type` or `/admin/settings` consistently

- **Location:** `frontend/src/components/Sidebar.jsx:67`
- **Category:** correctness / UX
- **Severity:** Low
- **Evidence:**

```js
const isActive = location.pathname === item.path;
```

- **Impact:** Exact-match means the Dashboard nav item is not highlighted on `/data/A1` (reached from the dashboard) and nested/detail routes have no active state. Broadens the "where am I" problem.
- **Fix:** Use `location.pathname === item.path || location.pathname.startsWith(item.path + "/")` (with care for `/`).

### [LOW] F-47 — AdminSettings form labels are not associated with inputs

- **Location:** `frontend/src/pages/AdminSettings.jsx:304`
- **Category:** a11y
- **Severity:** Low
- **Evidence:**

```jsx
<Label>Username</Label>
<Input value={cUsername} onChange={(e) => setCUsername(e.target.value)} />
```

- **Impact:** The "Create New User" fields (username, password, confirm, role) have no `htmlFor`/`id`, so clicking labels does not focus inputs and screen readers may not name them.
- **Fix:** Add `htmlFor`/`id` pairs (or wrap the input inside the `Label`).

### [LOW] F-48 — RAG/diagnostic history uses array index as a fallback key

- **Location:** `frontend/src/pages/DiagnosticAssistant.jsx:403`; `:159`
- **Category:** standards (React key)
- **Severity:** Low
- **Evidence:**

```jsx
{history.map((query, i) => (<HistoryItem key={query.id || i} query={query} />))}
...
{sources.map((src, i) => (<div key={i} ...>))}
```

- **Impact:** If the backend omits `id`, appended pages use positional keys; combined with the F-14 pagination bug, items can be reused with stale expanded state. Source list is static, so lower risk there.
- **Fix:** Require/derive a stable key (e.g., `query.query_id`), or use a composite of timestamp + text.

---

### [NIT] F-49 — Password minimum length differs between Signup and backend

- **Location:** `frontend/src/pages/Signup.jsx:18`
- **Category:** standards
- **Severity:** Nit
- **Evidence:**

```js
const passwordValid = password.length >= 8;
```

- **Impact:** Backend `/auth/register` enforces `len(password) >= 6`; the frontend is stricter, so a 6–7 char password is rejected client-side but would be accepted if the API were called directly. Only confusing, not a vulnerability.
- **Fix:** Align both to one constant (>8 recommended).

### [NIT] F-50 — Many installed Radix/UI dependencies are never imported

- **Location:** `frontend/package.json:16`
- **Category:** standards / performance
- **Severity:** Nit
- **Evidence:**

```json
"@radix-ui/react-avatar", "@radix-ui/react-dialog", "@radix-ui/react-dropdown-menu",
"@radix-ui/react-label", "@radix-ui/react-scroll-area", "@radix-ui/react-separator",
"@radix-ui/react-switch", "@radix-ui/react-tabs", "@radix-ui/react-tooltip", "motion"
```

- **Impact:** None of these are imported by `src` (verified). They are dead dependency surface (audit/upgrade noise), though tree-shaking keeps them out of the bundle if truly unused.
- **Fix:** Remove unused packages; add only when a component needs them.

### [NIT] F-51 — `selectedMetricSources` is state with no setter

- **Location:** `frontend/src/pages/Analytics.jsx:182`
- **Category:** standards
- **Severity:** Nit
- **Evidence:**

```js
const [selectedMetricSources] = useState(METRIC_SOURCES);
```

- **Impact:** Reading it creates an unnecessary dependency and signals a filter that cannot actually be changed. No user-visible bug today.
- **Fix:** Use a module constant, or add the intended setter/UI.

---

## Notes / Verification

- **XSS via RAG/markdown: not found.** `react-markdown` v10 without `rehype-raw` escapes embedded HTML and sanitises unsafe URL protocols; source/critique text is rendered as JSX text. No `dangerouslySetInnerHTML` exists in `src` (confirmed by search). The risk here is credential exposure (F-03), not HTML injection.
- **Admin authorization is enforced server-side.** `AdminRoute` is a client-only convenience gate, but every `/api/admin/*` route uses `Depends(require_admin)` (`backend/src/admin/admin_router.py`), so a bypassed UI gate does not grant admin data. Not reported as a standalone vulnerability.
- **CSRF:** cookie auth uses `SameSite=Lax`, which blocks cross-site state-changing requests; no CSRF token is used. Considered acceptable for this app, noted as defense-in-depth only (see F-30).
- **`backend/src/analysis/analysis.py:477-488`** confirms the `Title`/`Severity`/`Recommended_Action` field names used by `AnomalyData` are correct; the defect is record selection (F-01/F-07), not field naming.
- The Dockerfile's `node:26-alpine` base could not be flagged as wrong without registry verification and was left out.

- **Not executed:** the test suite and build (read-only audit). The mobile-width finding (F-08) is derived arithmetically from the fixed classes, not measured in a browser. F-01/F-02/F-07 are silent data-correctness issues with no console signal and need functional tests.
