# Session Trace Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a parallel "Trace View" to `amplifier-app-log-viewer` that organizes session events into a turn-based spine with collapsible agent delegation trees and a detail panel.

**Architecture:** New Flask route `GET /trace` serves `trace.html` with three vanilla JS modules — `trace-app.js` (orchestrator: session picker, turn detection, polling), `trace-tree.js` (collapsible turn spine with event bars), `detail-panel.js` (right panel with Summary + Raw tabs). All existing backend API endpoints are reused with zero changes to the existing frontend at `/`.

**Tech Stack:** Python 3.11+ / Flask 3.x (backend), Vanilla JavaScript (frontend), CSS with shared design tokens (`tokens.css`), existing `json-viewer.js` for JSON rendering, pytest for backend tests.

**Design Spec:** `docs/superpowers/specs/2026-04-15-session-trace-viewer-design.md`

---

## File Map

```
app-log-viewer/
├── amplifier_app_log_viewer/
│   ├── server.py                       ← MODIFY: add GET /trace route
│   ├── log_reader.py                   ← MODIFY: add delegation preview handling
│   ├── templates/
│   │   ├── index.html                  ← MODIFY: add view toggle link
│   │   └── trace.html                  ← CREATE: trace view template
│   └── static/
│       ├── trace/                      ← CREATE: new directory
│       │   ├── trace-app.js            ← CREATE: orchestrator class
│       │   ├── trace-tree.js           ← CREATE: turn spine + event bars
│       │   ├── detail-panel.js         ← CREATE: detail panel
│       │   └── trace.css               ← CREATE: trace-specific styles
│       ├── app.js                      ← UNTOUCHED
│       ├── style.css                   ← UNTOUCHED
│       └── tokens.css                  ← UNTOUCHED (shared)
└── tests/
    ├── test_trace_route.py             ← CREATE: route + integration tests
    └── test_log_reader.py              ← MODIFY: add delegation preview test
```

---

### Task 1: Flask Route + Backend Test

**Files:**
- Modify: `app-log-viewer/amplifier_app_log_viewer/server.py`
- Create: `app-log-viewer/tests/test_trace_route.py`

- [ ] **Step 1: Write the failing test**

Create `app-log-viewer/tests/test_trace_route.py`:

```python
"""Tests for the /trace route."""

import pytest
from amplifier_app_log_viewer.server import create_app


@pytest.fixture
def client(tmp_path):
    """Create a test client with a temporary projects directory."""
    app = create_app(projects_dir=tmp_path)
    app.config["TESTING"] = True
    with app.test_client() as client:
        yield client


def test_trace_route_returns_200(client):
    """GET /trace should return 200 with HTML content."""
    response = client.get("/trace")
    assert response.status_code == 200
    assert b"Amplifier Session Trace" in response.data
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd app-log-viewer && python -m pytest tests/test_trace_route.py::test_trace_route_returns_200 -v`
Expected: FAIL — 404 because `/trace` route doesn't exist yet.

- [ ] **Step 3: Add the /trace route to server.py**

In `app-log-viewer/amplifier_app_log_viewer/server.py`, add this route after the existing `index()` route (after line 222):

```python
@bp.route("/trace", strict_slashes=False)
def trace():
    """Serve trace view HTML page."""
    return render_template("trace.html")
```

Then create a minimal `app-log-viewer/amplifier_app_log_viewer/templates/trace.html`:

```html
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Amplifier Session Trace</title>
</head>
<body>
    <h1>Amplifier Session Trace</h1>
    <p>Trace view placeholder</p>
</body>
</html>
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd app-log-viewer && python -m pytest tests/test_trace_route.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/server.py amplifier_app_log_viewer/templates/trace.html tests/test_trace_route.py && git commit -m "feat: add GET /trace route with placeholder template"
```

---

### Task 2: Delegation Preview Enhancement

**Files:**
- Modify: `app-log-viewer/amplifier_app_log_viewer/log_reader.py`
- Modify: `app-log-viewer/tests/test_log_reader.py`

The existing `_compute_preview()` doesn't handle `delegate:` events, so delegation events show empty preview text. This makes them useless in both the existing event list and the new trace view. Add handling so delegations show the agent name and sub-session ID.

- [ ] **Step 1: Write the failing test**

Add to the end of `app-log-viewer/tests/test_log_reader.py`:

```python
def test_compute_preview_delegate_agent_spawned():
    """Test preview text for delegate:agent_spawned events."""
    from amplifier_app_log_viewer.log_reader import _compute_preview

    event = {
        "event": "delegate:agent_spawned",
        "data": {
            "agent": "foundation:explorer",
            "sub_session_id": "abc123_foundation-explorer",
        },
    }
    preview = _compute_preview(event)
    assert "foundation:explorer" in preview
    assert "abc123_foundation-explorer" in preview


def test_compute_preview_delegate_agent_completed():
    """Test preview text for delegate:agent_completed events."""
    from amplifier_app_log_viewer.log_reader import _compute_preview

    event = {
        "event": "delegate:agent_completed",
        "data": {
            "agent": "foundation:explorer",
            "sub_session_id": "abc123_foundation-explorer",
            "success": True,
        },
    }
    preview = _compute_preview(event)
    assert "foundation:explorer" in preview
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd app-log-viewer && python -m pytest tests/test_log_reader.py::test_compute_preview_delegate_agent_spawned -v`
Expected: FAIL — preview returns empty string for delegate events.

- [ ] **Step 3: Add delegation handling to _compute_preview**

In `app-log-viewer/amplifier_app_log_viewer/log_reader.py`, add this block inside `_compute_preview()`, after the `content_block` handler (after line 232) and before the final `return ""`:

```python
    # Delegation events
    if event_type.startswith("delegate:"):
        agent = data.get("agent") or data.get("agent_name") or ""
        sub_session_id = data.get("sub_session_id") or ""
        if agent and sub_session_id:
            return f"Agent: {agent} ({sub_session_id})"
        if agent:
            return f"Agent: {agent}"
        if sub_session_id:
            return f"Session: {sub_session_id}"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd app-log-viewer && python -m pytest tests/test_log_reader.py -v`
Expected: ALL PASS (existing tests still pass + new tests pass)

- [ ] **Step 5: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/log_reader.py tests/test_log_reader.py && git commit -m "feat: add delegation event preview text in log_reader"
```

---

### Task 3: trace.html Template + trace.css + Stub JS Files

**Files:**
- Replace: `app-log-viewer/amplifier_app_log_viewer/templates/trace.html`
- Create: `app-log-viewer/amplifier_app_log_viewer/static/trace/trace.css`
- Create: `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-tree.js` (stub)
- Create: `app-log-viewer/amplifier_app_log_viewer/static/trace/detail-panel.js` (stub)

- [ ] **Step 1: Create the static/trace/ directory**

```bash
mkdir -p app-log-viewer/amplifier_app_log_viewer/static/trace
```

- [ ] **Step 2: Replace trace.html with the full template**

Replace the placeholder `app-log-viewer/amplifier_app_log_viewer/templates/trace.html` with:

```html
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Amplifier Session Trace</title>
    <link rel="stylesheet" href="{{ url_for('static', filename='tokens.css') }}">
    <link rel="stylesheet" href="{{ url_for('static', filename='js/json-viewer/json-viewer.css') }}">
    <link rel="stylesheet" href="{{ url_for('static', filename='trace/trace.css') }}">
    <script>
        const API_BASE = '{{ BASE_PATH }}';
    </script>
</head>
<body>
    <div class="trace-container">
        <!-- Header -->
        <header class="trace-header">
            <div class="header-top">
                <h1>Amplifier Session Trace</h1>
                <span class="header-badge">Developer Tool</span>
                <nav class="view-toggle" id="view-toggle">
                    <a href="{{ url_for('app.index') }}" class="view-tab" id="events-view-link">Events</a>
                    <a href="{{ url_for('app.trace') }}" class="view-tab active">Trace</a>
                </nav>
            </div>
            <div class="header-controls">
                <select id="project-selector" class="selector">
                    <option value="">Select project...</option>
                </select>
                <select id="session-selector" class="selector selector-wide">
                    <option value="">Select session...</option>
                </select>
                <button id="refresh-btn" class="btn-icon" title="Refresh">&#x21bb;</button>
                <span id="session-info" class="session-info"></span>
            </div>
        </header>

        <!-- Main content: 2-pane layout -->
        <div class="trace-content">
            <!-- Turn Spine (left panel) -->
            <div class="turn-spine" id="turn-spine">
                <div class="welcome-message">
                    <p><strong>Amplifier Session Trace Viewer</strong></p>
                    <p>Select a project and session to view the trace</p>
                </div>
            </div>

            <!-- Detail Panel (right panel) -->
            <div class="detail-panel" id="detail-panel">
                <div class="detail-header">
                    <h3 id="detail-title">Event Details</h3>
                    <div class="detail-actions">
                        <button id="copy-event-btn" class="btn-small" title="Copy Event JSON">Copy</button>
                    </div>
                </div>
                <div class="detail-tabs">
                    <button class="tab-btn active" data-tab="summary">Summary</button>
                    <button class="tab-btn" data-tab="raw">Raw JSON</button>
                </div>
                <div class="detail-body">
                    <div id="summary-tab" class="tab-pane active">
                        <p class="placeholder-text">Select an event to view details</p>
                    </div>
                    <div id="raw-tab" class="tab-pane">
                        <div id="raw-json-container"></div>
                    </div>
                </div>
            </div>
        </div>
    </div>

    <script src="{{ url_for('static', filename='js/json-viewer/json-viewer.js') }}"></script>
    <script src="{{ url_for('static', filename='trace/detail-panel.js') }}"></script>
    <script src="{{ url_for('static', filename='trace/trace-tree.js') }}"></script>
    <script src="{{ url_for('static', filename='trace/trace-app.js') }}"></script>
    <script>
        document.addEventListener('DOMContentLoaded', () => {
            window.traceViewer = new TraceViewer(API_BASE);
        });
    </script>
</body>
</html>
```

- [ ] **Step 3: Create trace.css**

Create `app-log-viewer/amplifier_app_log_viewer/static/trace/trace.css`:

```css
/* Trace View Styles — imports tokens.css for design tokens */

/* Reset */
* { margin: 0; padding: 0; box-sizing: border-box; }

body {
    font-family: var(--font-family-ui);
    background-color: var(--color-bg-primary);
    color: var(--color-text-primary);
    overflow: hidden;
}

/* ── Layout ── */
.trace-container {
    display: flex;
    flex-direction: column;
    height: 100vh;
    width: 100vw;
}

/* ── Header ── */
.trace-header {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    padding: var(--space-3) var(--space-4);
    background-color: var(--color-bg-secondary);
    border-bottom: var(--border-width-1) solid var(--color-border-primary);
    flex-shrink: 0;
}

.header-top {
    display: flex;
    align-items: baseline;
    gap: var(--space-3);
}

.trace-header h1 {
    font-size: var(--font-size-lg);
    font-weight: var(--font-weight-semibold);
    color: var(--color-text-primary);
}

.header-badge {
    font-size: var(--font-size-sm);
    color: var(--color-text-secondary);
}

.header-controls {
    display: flex;
    gap: var(--space-2);
    align-items: center;
    flex-wrap: wrap;
}

.session-info {
    font-size: var(--font-size-sm);
    color: var(--color-text-secondary);
    font-family: var(--font-family-mono);
}

/* ── Selectors (match existing style.css patterns) ── */
.selector {
    padding: var(--space-2) var(--space-3);
    background-color: var(--color-bg-primary);
    color: var(--color-text-primary);
    border: var(--border-width-1) solid var(--color-border-primary);
    border-radius: var(--radius-md);
    font-size: var(--font-size-sm);
    font-family: var(--font-family-mono);
    min-width: 200px;
    cursor: pointer;
}

.selector-wide {
    min-width: 350px;
    flex: 1;
    max-width: 500px;
}

.btn-icon {
    padding: var(--space-2) var(--space-3);
    background: transparent;
    border: var(--border-width-1) solid var(--color-border-primary);
    border-radius: var(--radius-md);
    color: var(--color-text-secondary);
    cursor: pointer;
    font-size: var(--font-size-md);
}

.btn-icon:hover {
    color: var(--color-text-primary);
    border-color: var(--color-border-hover);
}

.btn-small {
    padding: var(--space-1) var(--space-3);
    background: transparent;
    border: var(--border-width-1) solid var(--color-border-primary);
    border-radius: var(--radius-sm);
    color: var(--color-text-secondary);
    cursor: pointer;
    font-size: var(--font-size-xs);
}

.btn-small:hover {
    color: var(--color-text-primary);
    border-color: var(--color-border-hover);
}

/* ── View Toggle ── */
.view-toggle {
    display: flex;
    gap: 0;
    margin-left: auto;
}

.view-tab {
    padding: var(--space-2) var(--space-4);
    font-size: var(--font-size-sm);
    color: var(--color-text-secondary);
    text-decoration: none;
    border: var(--border-width-1) solid var(--color-border-primary);
    background: transparent;
    cursor: pointer;
}

.view-tab:first-child {
    border-radius: var(--radius-md) 0 0 var(--radius-md);
}

.view-tab:last-child {
    border-radius: 0 var(--radius-md) var(--radius-md) 0;
    border-left: none;
}

.view-tab.active {
    background-color: var(--color-accent-primary-alpha);
    color: var(--color-accent-primary);
    border-color: var(--color-accent-primary);
}

.view-tab:hover:not(.active) {
    color: var(--color-text-primary);
    background-color: var(--color-bg-hover);
}

/* ── Main Content ── */
.trace-content {
    display: flex;
    flex: 1;
    overflow: hidden;
}

/* ── Turn Spine (left 40%) ── */
.turn-spine {
    width: 40%;
    min-width: 320px;
    overflow-y: auto;
    border-right: var(--border-width-1) solid var(--color-border-primary);
    background-color: var(--color-bg-primary);
}

.welcome-message {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    height: 100%;
    gap: var(--space-3);
    color: var(--color-text-secondary);
    text-align: center;
    padding: var(--space-6);
}

.welcome-message strong {
    color: var(--color-text-primary);
}

/* ── Turn Rows ── */
.turn-row {
    border-bottom: var(--border-width-1) solid var(--color-border-secondary);
}

.turn-header {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    padding: var(--space-3) var(--space-4);
    cursor: pointer;
    user-select: none;
    transition: background-color var(--duration-fast) var(--easing-smooth);
}

.turn-header:hover {
    background-color: var(--color-bg-hover);
}

.turn-chevron {
    font-size: var(--font-size-xs);
    color: var(--color-text-tertiary);
    width: 12px;
    flex-shrink: 0;
    transition: transform var(--duration-fast) var(--easing-smooth);
}

.turn-prompt {
    flex: 1;
    font-size: var(--font-size-sm);
    color: var(--color-text-primary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.turn-stats {
    display: flex;
    gap: var(--space-2);
    flex-shrink: 0;
}

.stat {
    font-size: var(--font-size-xs);
    color: var(--color-text-tertiary);
    font-family: var(--font-family-mono);
    padding: var(--space-1) var(--space-2);
    background-color: var(--color-bg-tertiary);
    border-radius: var(--radius-sm);
}

.stat-error {
    color: var(--color-status-error-fg);
    background-color: var(--color-status-error-bg);
}

.turn-active {
    font-size: var(--font-size-xs);
    color: var(--color-status-success-fg);
    animation: pulse 2s infinite;
}

@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}

/* ── Turn Body (event bars) ── */
.turn-body {
    padding: var(--space-2) var(--space-4) var(--space-3) var(--space-6);
}

.event-bar {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    padding: var(--space-1) var(--space-3);
    margin-bottom: 1px;
    border-radius: var(--radius-sm);
    font-size: var(--font-size-xs);
    font-family: var(--font-family-mono);
    cursor: pointer;
    min-height: 24px;
    min-width: 4px;
    opacity: 0;
    animation: fadeIn var(--duration-normal) var(--easing-enter) forwards;
    transition: background-color var(--duration-fast) var(--easing-smooth);
}

@keyframes fadeIn {
    from { opacity: 0; }
    to { opacity: 1; }
}

.event-bar:hover {
    filter: brightness(1.2);
}

.event-bar.selected {
    outline: var(--border-width-2) solid var(--color-accent-primary);
    outline-offset: -1px;
}

/* Event type colors */
.event-llm {
    background-color: rgba(163, 113, 247, 0.25);
    border-left: var(--border-width-3) solid #a371f7;
    color: #d2a8ff;
}

.event-tool {
    background-color: rgba(210, 153, 34, 0.2);
    border-left: var(--border-width-3) solid #d29922;
    color: #e3b341;
}

.event-delegate {
    background-color: rgba(88, 166, 255, 0.2);
    border-left: var(--border-width-3) solid #58a6ff;
    color: #79c0ff;
}

.event-prompt {
    background-color: rgba(63, 185, 80, 0.15);
    border-left: var(--border-width-3) solid #3fb950;
    color: #56d364;
}

.event-content {
    background-color: rgba(110, 118, 129, 0.1);
    border-left: var(--border-width-3) solid #6e7681;
    color: #8b949e;
}

.event-provider {
    background-color: rgba(121, 192, 255, 0.1);
    border-left: var(--border-width-3) solid #79c0ff;
    color: #a5d6ff;
}

.event-other {
    background-color: rgba(110, 118, 129, 0.1);
    border-left: var(--border-width-3) solid #484f58;
    color: #8b949e;
}

/* Error override — replaces category color */
.event-error {
    background-color: var(--color-status-error-bg) !important;
    border-left-color: #da3633 !important;
    color: var(--color-status-error-fg) !important;
}

.event-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    flex: 1;
}

.event-duration {
    font-size: var(--font-size-xs);
    color: var(--color-text-tertiary);
    flex-shrink: 0;
}

/* ── Delegation expand ── */
.delegation-expand {
    cursor: pointer;
    font-size: var(--font-size-xs);
    color: var(--color-accent-primary);
    padding: 0 var(--space-1);
    flex-shrink: 0;
}

.delegation-expand:hover {
    color: var(--color-text-primary);
}

.delegation-children {
    margin-left: var(--space-5);
    padding-left: var(--space-3);
    border-left: var(--border-width-2) solid var(--color-accent-primary);
    margin-top: var(--space-1);
    margin-bottom: var(--space-2);
}

.delegation-status {
    font-size: var(--font-size-xs);
    font-style: italic;
    color: var(--color-text-tertiary);
    padding: var(--space-2) var(--space-3);
}

/* ── Parallel delegation group ── */
.parallel-group {
    border-left: var(--border-width-2) solid var(--color-accent-primary);
    padding-left: var(--space-2);
    margin-bottom: var(--space-1);
}

.parallel-label {
    font-size: 10px;
    color: var(--color-text-tertiary);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    padding: 0 var(--space-2);
}

/* ── Detail Panel (right 60%) ── */
.detail-panel {
    flex: 1;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    background-color: var(--color-bg-primary);
}

.detail-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: var(--space-3) var(--space-4);
    border-bottom: var(--border-width-1) solid var(--color-border-primary);
    background-color: var(--color-bg-secondary);
}

.detail-header h3 {
    font-size: var(--font-size-md);
    font-weight: var(--font-weight-medium);
    color: var(--color-text-primary);
}

.detail-actions {
    display: flex;
    gap: var(--space-2);
}

/* ── Detail Tabs ── */
.detail-tabs {
    display: flex;
    gap: 0;
    border-bottom: var(--border-width-1) solid var(--color-border-primary);
    background-color: var(--color-bg-secondary);
    padding: 0 var(--space-4);
}

.tab-btn {
    padding: var(--space-2) var(--space-4);
    background: transparent;
    border: none;
    border-bottom: var(--border-width-2) solid transparent;
    color: var(--color-text-secondary);
    font-size: var(--font-size-sm);
    cursor: pointer;
}

.tab-btn:hover {
    color: var(--color-text-primary);
}

.tab-btn.active {
    color: var(--color-accent-primary);
    border-bottom-color: var(--color-accent-primary);
}

/* ── Detail Body ── */
.detail-body {
    flex: 1;
    overflow-y: auto;
    padding: var(--space-4);
}

.tab-pane {
    display: none;
}

.tab-pane.active {
    display: block;
}

.placeholder-text {
    color: var(--color-text-tertiary);
    font-style: italic;
    text-align: center;
    padding: var(--space-8);
}

/* ── Summary Tab ── */
.summary-section {
    margin-bottom: var(--space-5);
}

.summary-section h4 {
    font-size: var(--font-size-sm);
    font-weight: var(--font-weight-semibold);
    color: var(--color-text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: var(--space-3);
}

.summary-row {
    display: flex;
    padding: var(--space-2) 0;
    border-bottom: var(--border-width-1) solid var(--color-border-secondary);
    font-size: var(--font-size-sm);
}

.summary-key {
    width: 120px;
    flex-shrink: 0;
    color: var(--color-text-secondary);
    font-family: var(--font-family-mono);
    font-size: var(--font-size-code-sm);
}

.summary-value {
    flex: 1;
    color: var(--color-text-primary);
    word-break: break-word;
    font-family: var(--font-family-mono);
    font-size: var(--font-size-code-sm);
}

/* ── Raw JSON Tab ── */
#raw-json-container {
    font-family: var(--font-family-mono);
    font-size: var(--font-size-code-base);
    line-height: var(--line-height-code);
}

/* ── Empty/loading states ── */
.empty-state {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--space-8);
    color: var(--color-text-tertiary);
    font-style: italic;
}

.loading-state {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: var(--space-6);
    color: var(--color-text-secondary);
}
```

- [ ] **Step 4: Create stub JS files**

Create `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-tree.js`:

```js
// TraceTree — turn spine + event bar renderer
// Implemented in Task 6
```

Create `app-log-viewer/amplifier_app_log_viewer/static/trace/detail-panel.js`:

```js
// DetailPanel — event detail panel
// Implemented in Task 7
```

- [ ] **Step 5: Verify in browser**

Run: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`
Visit: `http://localhost:8180/trace`
Expected: Styled page with header (project/session dropdowns), empty left panel with welcome message, empty right detail panel. Console shows errors about `TraceViewer` not being defined (expected — created in Task 4).

- [ ] **Step 6: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/templates/trace.html amplifier_app_log_viewer/static/trace/ && git commit -m "feat: add trace.html template, trace.css layout, and JS stubs"
```

---

### Task 4: trace-app.js — Session Picker + Turn Detection

**Files:**
- Create: `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-app.js`

This is the orchestrator — loads projects/sessions, fetches events, detects turn boundaries, and coordinates between the tree and detail panel.

- [ ] **Step 1: Create trace-app.js**

Create `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-app.js`:

```js
/**
 * TraceViewer — orchestrator for the session trace view.
 *
 * Responsibilities:
 * - Session picker (project + session dropdowns)
 * - Event loading with pagination (all events via /api/events/list)
 * - Turn detection from lightweight event list
 * - Polling for real-time updates via /api/events/since
 * - Coordination between TraceTree (left) and DetailPanel (right)
 */

// ── Pure functions ──

function buildTurns(events) {
    const turns = [];
    let currentTurn = null;
    let turnIndex = 0;
    const preambleEvents = [];

    for (let i = 0; i < events.length; i++) {
        const evt = events[i];

        if (evt.event === 'prompt:submit') {
            // Close previous unclosed turn if any
            if (currentTurn) {
                currentTurn.endEvent = i - 1;
                currentTurn.endTs = events[i - 1].ts;
                finalizeTurn(currentTurn);
                turns.push(currentTurn);
            }
            currentTurn = {
                index: turnIndex++,
                startEvent: i,
                startTs: evt.ts,
                endEvent: null,
                endTs: null,
                userPrompt: evt.preview || 'User message',
                events: [evt],
                llmCalls: 0,
                toolCalls: 0,
                delegationCount: 0,
                tokenUsage: { input: 0, output: 0 },
                hasErrors: false,
                isActive: false,
                durationMs: 0,
                eventCount: 0,
            };
        } else if (evt.event === 'prompt:complete' && currentTurn) {
            currentTurn.events.push(evt);
            currentTurn.endEvent = i;
            currentTurn.endTs = evt.ts;
            finalizeTurn(currentTurn);
            turns.push(currentTurn);
            currentTurn = null;
        } else if (currentTurn) {
            currentTurn.events.push(evt);
            if (evt.event === 'llm:request') currentTurn.llmCalls++;
            if (evt.event === 'tool:pre') currentTurn.toolCalls++;
            if (evt.event === 'delegate:agent_spawned') currentTurn.delegationCount++;
            if (evt.lvl === 'error') currentTurn.hasErrors = true;
            // Extract token counts from llm:response preview ("NNN tokens")
            if (evt.event === 'llm:response' && evt.preview) {
                const tokenMatch = evt.preview.match(/(\d+)\s*tokens/);
                if (tokenMatch) currentTurn.tokenUsage.input += parseInt(tokenMatch[1], 10);
            }
        } else {
            preambleEvents.push(evt);
        }
    }

    // Handle unclosed turn (active session, mid-turn)
    if (currentTurn) {
        const lastEvt = events[events.length - 1];
        currentTurn.endEvent = events.length - 1;
        currentTurn.endTs = lastEvt.ts;
        currentTurn.isActive = true;
        finalizeTurn(currentTurn);
        turns.push(currentTurn);
    }

    // No prompt:submit found — wrap all events as a single "Session start" turn
    if (turns.length === 0 && events.length > 0) {
        const allEvents = preambleEvents.concat(events.filter(e =>
            !preambleEvents.includes(e)
        ));
        turns.push({
            index: 0,
            startEvent: 0,
            endEvent: events.length - 1,
            startTs: events[0].ts,
            endTs: events[events.length - 1].ts,
            userPrompt: 'Session start',
            events: events,
            llmCalls: events.filter(e => e.event === 'llm:request').length,
            toolCalls: events.filter(e => e.event === 'tool:pre').length,
            delegationCount: events.filter(e => e.event === 'delegate:agent_spawned').length,
            hasErrors: events.some(e => e.lvl === 'error'),
            isActive: false,
            durationMs: computeDurationMs(events[0].ts, events[events.length - 1].ts),
            eventCount: events.length,
        });
    }

    return { turns, preambleEvents };
}

function finalizeTurn(turn) {
    turn.durationMs = computeDurationMs(turn.startTs, turn.endTs);
    turn.eventCount = turn.events.length;
}

function computeDurationMs(startTs, endTs) {
    if (!startTs || !endTs) return 0;
    return new Date(endTs) - new Date(startTs);
}

function formatDuration(ms) {
    if (ms == null || ms <= 0) return '0ms';
    if (ms < 1000) return `${Math.round(ms)}ms`;
    if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`;
    return `${(ms / 60000).toFixed(1)}m`;
}


// ── TraceViewer class ──

class TraceViewer {
    constructor(apiBase = '') {
        this.apiBase = apiBase;
        this.projects = [];
        this.sessions = [];
        this.events = [];
        this.turns = [];
        this.currentProject = null;
        this.currentSessionId = null;

        // Polling state
        this._pollInterval = null;
        this._pollPosition = 0;
        this._pollLineCount = 0;
        this._pollSessionId = null;

        // DOM elements
        this.projectSelector = document.getElementById('project-selector');
        this.sessionSelector = document.getElementById('session-selector');
        this.refreshBtn = document.getElementById('refresh-btn');
        this.turnSpine = document.getElementById('turn-spine');
        this.sessionInfo = document.getElementById('session-info');

        // Components — graceful degradation if not loaded yet
        this.tree = (typeof TraceTree !== 'undefined')
            ? new TraceTree(this.turnSpine, {
                onEventClick: (evt) => this.handleEventClick(evt),
                onDelegationExpand: (evt, container) => this.handleDelegationExpand(evt, container),
            })
            : null;

        this.detailPanel = (typeof DetailPanel !== 'undefined')
            ? new DetailPanel(document.getElementById('detail-panel'), this.apiBase)
            : null;

        this.init();
    }

    buildUrl(path) {
        return this.apiBase + path;
    }

    init() {
        this.projectSelector.addEventListener('change', () => this.onProjectChange());
        this.sessionSelector.addEventListener('change', () => this.onSessionChange());
        this.refreshBtn.addEventListener('click', () => this.refresh());

        // Read URL params for view-switching context preservation
        const params = new URLSearchParams(window.location.search);
        const urlProject = params.get('project');
        const urlSession = params.get('session');

        if (urlProject) {
            this.pendingProject = urlProject;
            this.pendingSession = urlSession;
        }

        this.loadProjects();
    }

    async loadProjects() {
        try {
            const response = await fetch(this.buildUrl('/api/projects'));
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const data = await response.json();
            this.projects = data.projects || [];

            this.projectSelector.innerHTML = '<option value="">Select project...</option>';
            for (const project of this.projects) {
                const option = document.createElement('option');
                option.value = project.slug;
                option.textContent = `${project.slug} (${project.session_count} sessions)`;
                this.projectSelector.appendChild(option);
            }

            // Restore from URL params or auto-select first
            if (this.pendingProject && this.projects.find(p => p.slug === this.pendingProject)) {
                this.projectSelector.value = this.pendingProject;
                await this.loadSessions(this.pendingProject);
            } else if (this.projects.length > 0) {
                this.projectSelector.value = this.projects[0].slug;
                await this.loadSessions(this.projects[0].slug);
            }
        } catch (error) {
            console.error('Failed to load projects:', error);
        }
    }

    async loadSessions(projectSlug) {
        if (!projectSlug) {
            this.sessions = [];
            this.sessionSelector.innerHTML = '<option value="">Select session...</option>';
            return;
        }
        this.currentProject = projectSlug;

        try {
            const response = await fetch(
                this.buildUrl(`/api/sessions?project=${encodeURIComponent(projectSlug)}`)
            );
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const data = await response.json();
            this.sessions = data.sessions || [];

            // Sort by timestamp descending (most recent first)
            this.sessions.sort((a, b) => (b.timestamp || '').localeCompare(a.timestamp || ''));

            this.sessionSelector.innerHTML = '<option value="">Select session...</option>';
            for (const session of this.sessions) {
                const option = document.createElement('option');
                option.value = session.id;
                const shortId = session.id.substring(0, 8);
                const label = session.name ? `${shortId} — ${session.name}` : shortId;
                option.textContent = label;
                this.sessionSelector.appendChild(option);
            }

            // Restore from URL params or auto-select first
            if (this.pendingSession && this.sessions.find(s => s.id === this.pendingSession)) {
                this.sessionSelector.value = this.pendingSession;
                this.pendingSession = null;
                this.pendingProject = null;
                await this.loadSession(this.sessionSelector.value);
            } else if (this.sessions.length > 0) {
                this.pendingSession = null;
                this.pendingProject = null;
                this.sessionSelector.value = this.sessions[0].id;
                await this.loadSession(this.sessions[0].id);
            }
        } catch (error) {
            console.error('Failed to load sessions:', error);
        }
    }

    async loadSession(sessionId) {
        if (!sessionId) return;
        this.stopPolling();
        this.currentSessionId = sessionId;

        try {
            const result = await this.loadAllEvents(sessionId);
            this.events = result.events;
            this._pollPosition = result.tailPosition;
            this._pollLineCount = result.tailLineCount;

            const parsed = buildTurns(this.events);
            this.turns = parsed.turns;

            this.renderTurns();
            this.updateSessionInfo();
            this.updateViewToggleLinks();

            // Start polling for live updates
            this.startPolling(sessionId);
        } catch (error) {
            console.error('Failed to load session:', error);
            this.turnSpine.innerHTML =
                '<div class="empty-state">Failed to load session events</div>';
        }
    }

    async loadAllEvents(sessionId) {
        const allEvents = [];
        let offset = 0;
        const limit = 5000;
        let tailPosition = 0;
        let tailLineCount = 0;

        while (true) {
            const response = await fetch(this.buildUrl(
                `/api/events/list?session=${encodeURIComponent(sessionId)}&offset=${offset}&limit=${limit}`
            ));
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const data = await response.json();
            allEvents.push(...data.events);
            tailPosition = data.tail_position;
            tailLineCount = data.tail_line_count;
            if (!data.has_more) break;
            offset += data.events.length;
        }

        return { events: allEvents, tailPosition, tailLineCount };
    }

    renderTurns() {
        if (this.tree) {
            this.tree.render(this.turns, this.currentSessionId);
        } else {
            // Fallback: simple text rendering when TraceTree not loaded
            if (this.turns.length === 0) {
                this.turnSpine.innerHTML = '<div class="empty-state">Empty session — no events</div>';
                return;
            }
            this.turnSpine.innerHTML = this.turns.map(t =>
                `<div class="turn-row"><div class="turn-header">` +
                `<span class="turn-chevron">▶</span>` +
                `<span class="turn-prompt">${this.escapeHtml(t.userPrompt)}</span>` +
                `<span class="turn-stats">` +
                `<span class="stat">${t.eventCount} events</span>` +
                `<span class="stat">${formatDuration(t.durationMs)}</span>` +
                `</span></div></div>`
            ).join('');
        }
    }

    updateSessionInfo() {
        if (!this.sessionInfo) return;
        const totalEvents = this.events.length;
        const totalTurns = this.turns.length;
        this.sessionInfo.textContent = `${totalTurns} turn${totalTurns !== 1 ? 's' : ''}, ${totalEvents} events`;
    }

    updateViewToggleLinks() {
        const eventsLink = document.getElementById('events-view-link');
        if (!eventsLink) return;
        const params = new URLSearchParams();
        if (this.currentProject) params.set('project', this.currentProject);
        if (this.currentSessionId) params.set('session', this.currentSessionId);
        const qs = params.toString() ? '?' + params.toString() : '';
        eventsLink.href = this.buildUrl('/') + qs;
    }

    // ── Event handlers ──

    onProjectChange() {
        this.loadSessions(this.projectSelector.value);
    }

    onSessionChange() {
        this.loadSession(this.sessionSelector.value);
    }

    refresh() {
        if (this.currentSessionId) {
            this.loadSession(this.currentSessionId);
        } else if (this.currentProject) {
            this.loadSessions(this.currentProject);
        } else {
            this.loadProjects();
        }
    }

    handleEventClick(evt) {
        if (this.detailPanel) {
            // evt.sessionId may be set for child session events; fall back to current session
            const sessionId = evt._sessionId || this.currentSessionId;
            this.detailPanel.showEvent(sessionId, evt.line, evt.byte_offset);
        }
    }

    async handleDelegationExpand(evt, container) {
        // Fetch the full event to get sub_session_id
        const sessionId = evt._sessionId || this.currentSessionId;
        try {
            const url = evt.byte_offset !== undefined
                ? this.buildUrl(`/api/events/${encodeURIComponent(sessionId)}/${evt.line}?byte_offset=${evt.byte_offset}`)
                : this.buildUrl(`/api/events/${encodeURIComponent(sessionId)}/${evt.line}`);
            const response = await fetch(url);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const fullEvent = await response.json();

            const subSessionId = fullEvent.data?.sub_session_id;
            if (!subSessionId) {
                container.innerHTML = '<div class="delegation-status">No sub-session ID found</div>';
                return;
            }

            // Load child session events
            const result = await this.loadAllEvents(subSessionId);
            const childParsed = buildTurns(result.events);

            if (this.tree) {
                this.tree.renderChildSession(childParsed.turns, result.events, subSessionId, container);
            }
        } catch (error) {
            console.error('Failed to expand delegation:', error);
            container.innerHTML = '<div class="delegation-status">Failed to load child session</div>';
        }
    }

    // ── Polling ──

    startPolling(sessionId) {
        this.stopPolling();
        this._pollSessionId = sessionId;

        this._pollInterval = setInterval(async () => {
            if (this._pollSessionId !== sessionId) return;
            try {
                const url = this.buildUrl(
                    `/api/events/since?session=${encodeURIComponent(sessionId)}` +
                    `&position=${this._pollPosition}&line_count=${this._pollLineCount}`
                );
                const response = await fetch(url);
                if (!response.ok) return;
                const data = await response.json();

                if (data.events && data.events.length > 0) {
                    this.events.push(...data.events);
                    const parsed = buildTurns(this.events);
                    this.turns = parsed.turns;
                    this.renderTurns();
                    this.updateSessionInfo();
                }
                this._pollPosition = data.position;
                this._pollLineCount = data.line_count;
            } catch (e) {
                // Silently handle poll errors
            }
        }, 2000);
    }

    stopPolling() {
        if (this._pollInterval) {
            clearInterval(this._pollInterval);
            this._pollInterval = null;
        }
        this._pollSessionId = null;
    }

    escapeHtml(str) {
        if (!str) return '';
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }
}
```

- [ ] **Step 2: Verify in browser**

Run: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`
Visit: `http://localhost:8180/trace`
Expected: Project dropdown populates. Selecting a project loads sessions. Selecting a session shows turn rows in the left panel (simple text rendering — "Turn 1: message (N events, Xs)"). Detail panel not wired yet.

- [ ] **Step 3: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/static/trace/trace-app.js && git commit -m "feat: add trace-app.js with session picker and turn detection"
```

---

### Task 5: trace-tree.js — Turn Spine + Event Bars

**Files:**
- Replace: `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-tree.js`

- [ ] **Step 1: Create trace-tree.js**

Replace the stub `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-tree.js` with:

```js
/**
 * TraceTree — renders the turn spine and collapsible event trees.
 *
 * Responsibilities:
 * - Render turn rows (collapsed by default)
 * - Expand/collapse turns to show event bars
 * - Color-code events by type
 * - Handle delegation ▶ expand buttons
 * - Render child session events inline
 */

class TraceTree {
    constructor(container, callbacks) {
        this.container = container;
        this.onEventClick = callbacks.onEventClick || (() => {});
        this.onDelegationExpand = callbacks.onDelegationExpand || (() => {});
        this.expandedTurns = new Set();
        this.expandedDelegations = new Set();
        this.turns = [];
        this.sessionId = null;
    }

    render(turns, sessionId) {
        this.turns = turns;
        this.sessionId = sessionId;
        this.container.innerHTML = '';

        if (turns.length === 0) {
            this.container.innerHTML = '<div class="empty-state">Empty session — no events</div>';
            return;
        }

        for (const turn of turns) {
            this.container.appendChild(this.createTurnRow(turn));
        }
    }

    createTurnRow(turn) {
        const row = document.createElement('div');
        row.className = 'turn-row';
        row.dataset.turnIndex = turn.index;

        const header = document.createElement('div');
        header.className = 'turn-header';

        const chevron = document.createElement('span');
        chevron.className = 'turn-chevron';
        chevron.textContent = '▶';

        const prompt = document.createElement('span');
        prompt.className = 'turn-prompt';
        prompt.textContent = turn.userPrompt || 'Turn ' + (turn.index + 1);

        const stats = document.createElement('span');
        stats.className = 'turn-stats';

        const statParts = [];
        if (turn.delegationCount > 0) {
            statParts.push(`<span class="stat">${turn.delegationCount} agent${turn.delegationCount > 1 ? 's' : ''}</span>`);
        }
        if (turn.toolCalls > 0) {
            statParts.push(`<span class="stat">${turn.toolCalls} tool${turn.toolCalls > 1 ? 's' : ''}</span>`);
        }
        if (turn.tokenUsage && turn.tokenUsage.input > 0) {
            statParts.push(`<span class="stat">${(turn.tokenUsage.input / 1000).toFixed(1)}k tokens</span>`);
        }
        statParts.push(`<span class="stat">${formatDuration(turn.durationMs)}</span>`);
        statParts.push(`<span class="stat">${turn.eventCount} events</span>`);
        if (turn.hasErrors) {
            statParts.push('<span class="stat stat-error">⚠ errors</span>');
        }
        stats.innerHTML = statParts.join('');

        header.appendChild(chevron);
        header.appendChild(prompt);
        header.appendChild(stats);

        if (turn.isActive) {
            const active = document.createElement('span');
            active.className = 'turn-active';
            active.textContent = '● live';
            header.appendChild(active);
        }

        header.addEventListener('click', () => this.toggleTurn(turn.index, row));
        row.appendChild(header);

        // Body container for event bars (hidden by default)
        const body = document.createElement('div');
        body.className = 'turn-body';
        body.style.display = 'none';
        row.appendChild(body);

        return row;
    }

    toggleTurn(turnIndex, row) {
        const body = row.querySelector('.turn-body');
        const chevron = row.querySelector('.turn-chevron');

        if (this.expandedTurns.has(turnIndex)) {
            body.style.display = 'none';
            chevron.textContent = '▶';
            this.expandedTurns.delete(turnIndex);
        } else {
            if (body.children.length === 0) {
                this.renderEventBars(this.turns[turnIndex], body, this.sessionId);
            }
            body.style.display = 'block';
            chevron.textContent = '▼';
            this.expandedTurns.add(turnIndex);
        }
    }

    renderEventBars(turn, container, sessionId) {
        const events = turn.events;
        const turnDurationMs = turn.durationMs || 1;

        for (let i = 0; i < events.length; i++) {
            const evt = events[i];
            const bar = this.createEventBar(evt, events, i, turnDurationMs, sessionId);
            container.appendChild(bar);
        }
    }

    createEventBar(evt, events, index, turnDurationMs, sessionId) {
        const bar = document.createElement('div');
        const category = this.getEventCategory(evt.event);
        bar.className = `event-bar event-${category}`;

        // Error override
        if (evt.lvl === 'error') {
            bar.classList.add('event-error');
        }

        // Duration: time to next event
        let durationMs = 0;
        if (index < events.length - 1) {
            durationMs = computeDurationMs(evt.ts, events[index + 1].ts);
        }

        // Width proportional to turn duration. Use flex-grow for proportion.
        const proportion = turnDurationMs > 0 ? durationMs / turnDurationMs : 0;
        bar.style.flexGrow = Math.max(proportion, 0).toString();
        bar.style.flexShrink = '0';
        bar.style.flexBasis = '4px';

        // Label
        const label = document.createElement('span');
        label.className = 'event-label';
        label.textContent = evt.preview || evt.event || 'event';
        bar.appendChild(label);

        // Duration text for significant durations
        if (durationMs >= 100) {
            const dur = document.createElement('span');
            dur.className = 'event-duration';
            dur.textContent = formatDuration(durationMs);
            bar.appendChild(dur);
        }

        // Tag the event with its session for detail panel fetch
        evt._sessionId = sessionId;

        // Click → show detail
        bar.addEventListener('click', (e) => {
            e.stopPropagation();
            this.container.querySelectorAll('.event-bar.selected').forEach(b => b.classList.remove('selected'));
            bar.classList.add('selected');
            this.onEventClick(evt);
        });

        // Delegation expand button
        if (evt.event === 'delegate:agent_spawned') {
            const expandBtn = document.createElement('span');
            expandBtn.className = 'delegation-expand';
            expandBtn.textContent = '▶';

            const delegationKey = `${sessionId}:${evt.line}`;
            expandBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                if (this.expandedDelegations.has(delegationKey)) return; // Already expanded
                this.expandedDelegations.add(delegationKey);
                expandBtn.textContent = '▼';

                const childContainer = document.createElement('div');
                childContainer.className = 'delegation-children';
                childContainer.innerHTML = '<div class="delegation-status">Loading child session...</div>';
                bar.parentNode.insertBefore(childContainer, bar.nextSibling);

                this.onDelegationExpand(evt, childContainer);
            });

            bar.prepend(expandBtn);
        }

        // Delegation completed — show success/failure indicator and apply failure styling
        if (evt.event === 'delegate:agent_completed') {
            // Check preview for success/failure — preview contains "Agent: name (id)"
            // For failures, the event data has success: false, but we only have preview here.
            // The lvl field may also be "error" for failures.
            if (evt.lvl === 'error') {
                bar.classList.add('event-error');
            }
            const indicator = document.createElement('span');
            indicator.className = 'event-duration';
            indicator.textContent = evt.lvl === 'error' ? '✗' : '✓';
            bar.appendChild(indicator);
        }

        return bar;
    }

    renderChildSession(childTurns, childEvents, childSessionId, container) {
        container.innerHTML = '';

        if (childEvents.length === 0) {
            container.innerHTML = '<div class="delegation-status">Empty child session</div>';
            return;
        }

        // If child has turns, render them as nested turn rows
        if (childTurns.length > 0) {
            for (const turn of childTurns) {
                const turnRow = this.createChildTurnRow(turn, childSessionId);
                container.appendChild(turnRow);
            }
        } else {
            // No turns — render event bars directly
            const barContainer = document.createElement('div');
            const totalDuration = computeDurationMs(childEvents[0].ts, childEvents[childEvents.length - 1].ts) || 1;
            for (let i = 0; i < childEvents.length; i++) {
                const bar = this.createEventBar(childEvents[i], childEvents, i, totalDuration, childSessionId);
                barContainer.appendChild(bar);
            }
            container.appendChild(barContainer);
        }
    }

    createChildTurnRow(turn, sessionId) {
        const row = document.createElement('div');
        row.className = 'turn-row';

        const header = document.createElement('div');
        header.className = 'turn-header';

        const chevron = document.createElement('span');
        chevron.className = 'turn-chevron';
        chevron.textContent = '▶';

        const prompt = document.createElement('span');
        prompt.className = 'turn-prompt';
        prompt.textContent = turn.userPrompt || 'Turn ' + (turn.index + 1);

        const stats = document.createElement('span');
        stats.className = 'turn-stats';
        stats.innerHTML = `<span class="stat">${turn.eventCount} events</span>` +
            `<span class="stat">${formatDuration(turn.durationMs)}</span>`;

        header.appendChild(chevron);
        header.appendChild(prompt);
        header.appendChild(stats);

        const body = document.createElement('div');
        body.className = 'turn-body';
        body.style.display = 'none';

        header.addEventListener('click', () => {
            const isExpanded = body.style.display !== 'none';
            if (isExpanded) {
                body.style.display = 'none';
                chevron.textContent = '▶';
            } else {
                if (body.children.length === 0) {
                    this.renderEventBars(turn, body, sessionId);
                }
                body.style.display = 'block';
                chevron.textContent = '▼';
            }
        });

        row.appendChild(header);
        row.appendChild(body);
        return row;
    }

    getEventCategory(eventType) {
        if (!eventType) return 'other';
        if (eventType.startsWith('llm:')) return 'llm';
        if (eventType.startsWith('tool:')) return 'tool';
        if (eventType.startsWith('delegate:')) return 'delegate';
        if (eventType.startsWith('prompt:')) return 'prompt';
        if (eventType.startsWith('content_block:')) return 'content';
        if (eventType.startsWith('provider:')) return 'provider';
        return 'other';
    }

    parseDelegationPreview(preview) {
        if (!preview) return null;
        // Preview format: "Agent: name (sub_session_id)"
        const match = preview.match(/^Agent:\s*(.+?)(?:\s*\((.+)\))?$/);
        if (match) return { agent: match[1], subSessionId: match[2] || null };
        return null;
    }
}
```

- [ ] **Step 2: Verify in browser**

Run: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`
Visit: `http://localhost:8180/trace`
Expected: Select a session. Turn rows appear with stats. Click a turn row → it expands to show color-coded event bars. Click again → collapses. Event bars show labels (event type or preview text). Duration badges appear on bars with ≥100ms duration. Delegation events show ▶ expand button.

- [ ] **Step 3: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/static/trace/trace-tree.js && git commit -m "feat: add trace-tree.js with turn spine and event bars"
```

---

### Task 6: detail-panel.js — Event Detail with Tabs

**Files:**
- Replace: `app-log-viewer/amplifier_app_log_viewer/static/trace/detail-panel.js`

- [ ] **Step 1: Create detail-panel.js**

Replace the stub `app-log-viewer/amplifier_app_log_viewer/static/trace/detail-panel.js` with:

```js
/**
 * DetailPanel — renders the right-side event detail panel.
 *
 * Responsibilities:
 * - Fetch full event by session_id + line_num + byte_offset (O(1))
 * - Render Summary tab: structured key-value pairs
 * - Render Raw tab: full JSON with syntax highlighting via JSONViewer
 * - Tab switching
 * - Copy event JSON to clipboard
 */

class DetailPanel {
    constructor(container, apiBase = '') {
        this.container = container;
        this.apiBase = apiBase;
        this.currentEvent = null;

        // DOM elements
        this.titleEl = container.querySelector('#detail-title');
        this.summaryTab = container.querySelector('#summary-tab');
        this.rawTab = container.querySelector('#raw-tab');
        this.rawContainer = container.querySelector('#raw-json-container');
        this.copyBtn = container.querySelector('#copy-event-btn');
        this.tabButtons = container.querySelectorAll('.tab-btn');

        // Event listeners
        this.tabButtons.forEach(btn => {
            btn.addEventListener('click', () => this.switchTab(btn.dataset.tab));
        });

        if (this.copyBtn) {
            this.copyBtn.addEventListener('click', () => this.copyEventJson());
        }
    }

    async showEvent(sessionId, lineNum, byteOffset) {
        try {
            let url = `${this.apiBase}/api/events/${encodeURIComponent(sessionId)}/${lineNum}`;
            if (byteOffset !== undefined && byteOffset !== null) {
                url += `?byte_offset=${byteOffset}`;
            }

            const response = await fetch(url);
            if (!response.ok) {
                this.showError(`Failed to load event (HTTP ${response.status})`);
                return;
            }

            const event = await response.json();
            this.currentEvent = event;
            this.renderEvent(event);
        } catch (error) {
            console.error('Failed to fetch event detail:', error);
            this.showError('Failed to load event details');
        }
    }

    renderEvent(event) {
        // Update title
        this.titleEl.textContent = event.event || 'Event';

        // Render Summary tab
        this.renderSummary(event);

        // Render Raw tab
        this.renderRaw(event);
    }

    renderSummary(event) {
        const rows = [];

        // Basic fields
        rows.push(this.summaryRow('Type', event.event || '—'));
        rows.push(this.summaryRow('Timestamp', event.ts || '—'));
        rows.push(this.summaryRow('Level', event.lvl || '—'));

        if (event.session_id) {
            rows.push(this.summaryRow('Session', event.session_id));
        }

        // Event-specific summary
        const data = event.data || {};

        if (event.event === 'llm:request' || event.event === 'llm:response') {
            const nestedData = data.data || data;
            if (nestedData.provider) {
                rows.push(this.summaryRow('Provider', nestedData.provider));
            }
            if (nestedData.model) {
                rows.push(this.summaryRow('Model', nestedData.model));
            }
            const usage = nestedData.usage || nestedData.response?.usage || {};
            if (usage.input_tokens) {
                rows.push(this.summaryRow('Input tokens', usage.input_tokens.toLocaleString()));
            }
            if (usage.output_tokens) {
                rows.push(this.summaryRow('Output tokens', usage.output_tokens.toLocaleString()));
            }
            if (data.duration_ms) {
                rows.push(this.summaryRow('Duration', formatDuration(data.duration_ms)));
            }
        }

        if (event.event === 'tool:pre' || event.event === 'tool:post') {
            const toolName = data.tool_name || data.name || '—';
            rows.push(this.summaryRow('Tool', toolName));
            if (data.duration_ms) {
                rows.push(this.summaryRow('Duration', formatDuration(data.duration_ms)));
            }
        }

        if (event.event?.startsWith('delegate:')) {
            if (data.agent) rows.push(this.summaryRow('Agent', data.agent));
            if (data.sub_session_id) rows.push(this.summaryRow('Sub-session', data.sub_session_id));
            if (data.parallel_group_id) rows.push(this.summaryRow('Parallel group', data.parallel_group_id));
            if (data.success !== undefined) {
                rows.push(this.summaryRow('Success', data.success ? '✓ true' : '✗ false'));
            }
        }

        if (event.event === 'prompt:submit') {
            const prompt = data.prompt || '';
            if (prompt) {
                const truncated = prompt.length > 500 ? prompt.substring(0, 500) + '...' : prompt;
                rows.push(this.summaryRow('Prompt', truncated));
            }
        }

        this.summaryTab.innerHTML =
            '<div class="summary-section"><h4>Event</h4>' +
            rows.join('') +
            '</div>';

        // Data section — show top-level data keys
        if (data && Object.keys(data).length > 0) {
            const dataRows = Object.keys(data).map(key => {
                const val = data[key];
                const display = typeof val === 'object'
                    ? JSON.stringify(val).substring(0, 100) + (JSON.stringify(val).length > 100 ? '...' : '')
                    : String(val);
                return this.summaryRow(key, display);
            });
            this.summaryTab.innerHTML +=
                '<div class="summary-section"><h4>Data</h4>' +
                dataRows.join('') +
                '</div>';
        }
    }

    summaryRow(key, value) {
        const escaped = this.escapeHtml(String(value));
        return `<div class="summary-row"><span class="summary-key">${this.escapeHtml(key)}</span><span class="summary-value">${escaped}</span></div>`;
    }

    renderRaw(event) {
        this.rawContainer.innerHTML = '';

        if (typeof JSONViewer !== 'undefined') {
            const viewer = new JSONViewer(this.rawContainer, {
                maxTextLength: 200,
                smartExpansion: true,
                forceExpand: false,
            });
            viewer.render(event);
        } else {
            // Fallback: plain JSON
            const pre = document.createElement('pre');
            pre.style.whiteSpace = 'pre-wrap';
            pre.style.wordBreak = 'break-word';
            pre.textContent = JSON.stringify(event, null, 2);
            this.rawContainer.appendChild(pre);
        }
    }

    showError(message) {
        this.titleEl.textContent = 'Error';
        this.summaryTab.innerHTML = `<div class="placeholder-text">${this.escapeHtml(message)}</div>`;
        this.rawContainer.innerHTML = '';
    }

    switchTab(tabName) {
        this.tabButtons.forEach(btn => {
            btn.classList.toggle('active', btn.dataset.tab === tabName);
        });

        const panes = this.container.querySelectorAll('.tab-pane');
        panes.forEach(pane => {
            pane.classList.toggle('active', pane.id === `${tabName}-tab`);
        });
    }

    async copyEventJson() {
        if (!this.currentEvent) return;
        try {
            await navigator.clipboard.writeText(JSON.stringify(this.currentEvent, null, 2));
            const original = this.copyBtn.textContent;
            this.copyBtn.textContent = 'Copied!';
            setTimeout(() => { this.copyBtn.textContent = original; }, 1500);
        } catch (e) {
            console.error('Copy failed:', e);
        }
    }

    escapeHtml(str) {
        if (!str) return '';
        const div = document.createElement('div');
        div.textContent = str;
        return div.innerHTML;
    }
}
```

- [ ] **Step 2: Verify in browser**

Run: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`
Visit: `http://localhost:8180/trace`
Expected: Select session → expand a turn → click an event bar → right panel shows event details. Summary tab shows structured key-value pairs (Type, Timestamp, Level, etc.). Switch to Raw tab — see full JSON with syntax highlighting. Click Copy — JSON copied to clipboard.

- [ ] **Step 3: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/static/trace/detail-panel.js && git commit -m "feat: add detail-panel.js with Summary and Raw tabs"
```

---

### Task 7: Error States + Edge Cases

**Files:**
- Modify: `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-tree.js`
- Modify: `app-log-viewer/amplifier_app_log_viewer/static/trace/trace-app.js`

- [ ] **Step 1: Add parallel delegation grouping to trace-tree.js**

In `trace-tree.js`, add this method to the `TraceTree` class (after `renderEventBars`):

```js
    renderEventBarsGrouped(turn, container, sessionId) {
        const events = turn.events;
        const turnDurationMs = turn.durationMs || 1;

        let i = 0;
        while (i < events.length) {
            const evt = events[i];

            // Check for parallel delegation group
            if (evt.event === 'delegate:agent_spawned') {
                const preview = this.parseDelegationPreview(evt.preview);
                // Look ahead for consecutive agent_spawned events (parallel group)
                let groupEnd = i + 1;
                while (groupEnd < events.length && events[groupEnd].event === 'delegate:agent_spawned') {
                    groupEnd++;
                }

                if (groupEnd - i > 1) {
                    // Parallel group: wrap in a container
                    const group = document.createElement('div');
                    group.className = 'parallel-group';
                    const label = document.createElement('span');
                    label.className = 'parallel-label';
                    label.textContent = 'parallel';
                    group.appendChild(label);

                    for (let j = i; j < groupEnd; j++) {
                        const bar = this.createEventBar(events[j], events, j, turnDurationMs, sessionId);
                        group.appendChild(bar);
                    }
                    container.appendChild(group);
                    i = groupEnd;
                    continue;
                }
            }

            const bar = this.createEventBar(evt, events, i, turnDurationMs, sessionId);
            container.appendChild(bar);
            i++;
        }
    }
```

Then update `renderEventBars` to call `renderEventBarsGrouped` instead of the inline loop. Replace the body of the existing `renderEventBars` method:

```js
    renderEventBars(turn, container, sessionId) {
        this.renderEventBarsGrouped(turn, container, sessionId);
    }
```

- [ ] **Step 2: Add self-delegation detection**

In `trace-tree.js`, update the delegation expand click handler inside `createEventBar`. After the line `expandBtn.textContent = '▶';`, add a self-delegation label check:

```js
            // Self-delegation detection
            const preview = this.parseDelegationPreview(evt.preview);
            if (preview && preview.agent === 'self') {
                label.textContent = 'self-delegation' + (preview.subSessionId ? ` (${preview.subSessionId})` : '');
            }
```

Also, update the `parseDelegationPreview` method to detect self-delegation from session ID suffix:

Add this check inside `renderChildSession`, at the top of the method:

```js
        // Detect self-delegation from session ID
        const isSelfDelegation = childSessionId.endsWith('_self');
```

- [ ] **Step 3: Add empty session and error handling to trace-app.js**

In `trace-app.js`, update the `loadSession` method's catch block and add handling for zero-event sessions. The current `renderTurns` fallback already handles empty state. No changes needed — verify that:

1. Sessions with 0 events show "Empty session — no events"
2. Sessions with no `prompt:submit` show a single "Session start" turn
3. Failed loads show error message

- [ ] **Step 4: Verify in browser**

Run: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`
Expected:
- Sessions with errors: error events show red bars (`event-error` class)
- Turn headers with errors: show "⚠ errors" badge
- Parallel delegations: grouped with shared left border + "parallel" label
- Empty sessions: show "Empty session — no events" placeholder
- Sessions without `prompt:submit`: single "Session start" turn

- [ ] **Step 5: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/static/trace/trace-tree.js amplifier_app_log_viewer/static/trace/trace-app.js && git commit -m "feat: add parallel delegation grouping, self-delegation detection, and error states"
```

---

### Task 8: View Toggle in Both Templates

**Files:**
- Modify: `app-log-viewer/amplifier_app_log_viewer/templates/index.html`

The trace.html already has the view toggle. Now add it to index.html so users can switch from the Events view to the Trace view.

- [ ] **Step 1: Add view toggle to index.html**

In `app-log-viewer/amplifier_app_log_viewer/templates/index.html`, inside the `.header-top` div (after the `<span class="version">` line, around line 22), add:

```html
                <nav class="view-toggle" style="display:flex;gap:0;margin-left:auto;">
                    <a href="{{ url_for('app.index') }}" class="view-tab-link active" style="padding:4px 12px;font-size:12px;border:1px solid var(--color-border-primary);border-radius:6px 0 0 6px;text-decoration:none;color:var(--color-accent-primary);background:var(--color-accent-primary-alpha);border-color:var(--color-accent-primary);">Events</a>
                    <a href="{{ url_for('app.trace') }}" id="trace-view-link" class="view-tab-link" style="padding:4px 12px;font-size:12px;border:1px solid var(--color-border-primary);border-radius:0 6px 6px 0;border-left:none;text-decoration:none;color:var(--color-text-secondary);">Trace</a>
                </nav>
```

Note: Inline styles are used to avoid modifying `style.css` (which is untouched per the spec). The view toggle is minimal — just two links.

- [ ] **Step 2: Add context-preserving JS to index.html**

In `app-log-viewer/amplifier_app_log_viewer/templates/index.html`, add this script block before the closing `</body>` tag, after the existing `<script>` block:

```html
    <script>
        // Update trace view link with current project/session for context preservation
        function updateTraceLink() {
            const traceLink = document.getElementById('trace-view-link');
            if (!traceLink || !window.logViewer) return;
            const params = new URLSearchParams();
            const project = document.getElementById('project-selector')?.value;
            const session = document.getElementById('session-selector')?.value;
            if (project) params.set('project', project);
            if (session) params.set('session', session);
            const qs = params.toString() ? '?' + params.toString() : '';
            traceLink.href = '{{ url_for("app.trace") }}' + qs;
        }
        // Update link when selectors change
        document.getElementById('project-selector')?.addEventListener('change', updateTraceLink);
        document.getElementById('session-selector')?.addEventListener('change', updateTraceLink);
        // Initial update after LogViewer initializes
        setTimeout(updateTraceLink, 1000);
    </script>
```

- [ ] **Step 3: Verify in browser**

Run: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`
Visit: `http://localhost:8180/`
Expected: View toggle appears in the header (Events active, Trace link). Select a project and session, then click "Trace" — the trace view opens with the same project/session preselected.
Visit: `http://localhost:8180/trace`
Expected: View toggle appears (Trace active, Events link). Select a session, then click "Events" — the events view opens with the same project/session context.

- [ ] **Step 4: Commit**

```bash
cd app-log-viewer && git add amplifier_app_log_viewer/templates/index.html && git commit -m "feat: add view toggle to index.html for Events/Trace switching"
```

---

### Task 9: Backend Integration Tests

**Files:**
- Modify: `app-log-viewer/tests/test_trace_route.py`

- [ ] **Step 1: Add comprehensive route tests**

Add these tests to `app-log-viewer/tests/test_trace_route.py`:

```python
def test_trace_route_contains_view_toggle(client):
    """GET /trace should contain view toggle links."""
    response = client.get("/trace")
    assert response.status_code == 200
    assert b"Events" in response.data
    assert b"Trace" in response.data


def test_trace_route_loads_css(client):
    """GET /trace should reference trace.css."""
    response = client.get("/trace")
    assert b"trace/trace.css" in response.data


def test_trace_route_loads_js_files(client):
    """GET /trace should reference all three JS files."""
    response = client.get("/trace")
    assert b"trace/trace-app.js" in response.data
    assert b"trace/trace-tree.js" in response.data
    assert b"trace/detail-panel.js" in response.data


def test_trace_route_loads_json_viewer(client):
    """GET /trace should reference json-viewer.js for Raw tab."""
    response = client.get("/trace")
    assert b"json-viewer/json-viewer.js" in response.data


def test_trace_static_files_exist(client):
    """All trace static files should be servable."""
    for path in [
        "/static/trace/trace.css",
        "/static/trace/trace-app.js",
        "/static/trace/trace-tree.js",
        "/static/trace/detail-panel.js",
    ]:
        response = client.get(path)
        assert response.status_code == 200, f"Failed to load {path}"


def test_trace_route_with_base_path(tmp_path):
    """GET /trace should work with base_path configured."""
    from amplifier_app_log_viewer.server import create_app

    app = create_app(projects_dir=tmp_path, base_path="/log-viewer")
    app.config["TESTING"] = True
    with app.test_client() as client:
        response = client.get("/log-viewer/trace")
        assert response.status_code == 200
        assert b"Amplifier Session Trace" in response.data


def test_index_route_contains_trace_link(client):
    """GET / should contain a link to the trace view."""
    response = client.get("/")
    assert response.status_code == 200
    assert b"Trace" in response.data
```

- [ ] **Step 2: Run all tests**

Run: `cd app-log-viewer && python -m pytest tests/ -v`
Expected: ALL PASS. Both new trace tests and all existing tests.

- [ ] **Step 3: Commit**

```bash
cd app-log-viewer && git add tests/test_trace_route.py && git commit -m "test: add comprehensive backend tests for trace view"
```

---

### Task 10: Final Integration Testing

**Files:** None (verification only)

This task verifies the complete trace view works end-to-end with real Amplifier session data.

- [ ] **Step 1: Run the full test suite**

Run: `cd app-log-viewer && python -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 2: Run type checks**

Run: `cd app-log-viewer && python -m pyright amplifier_app_log_viewer/ --pythonversion 3.11 2>/dev/null || echo "pyright not installed, skipping"`

- [ ] **Step 3: Manual verification checklist**

Start the server: `cd app-log-viewer && python -m amplifier_app_log_viewer serve`

Verify each item in browser at `http://localhost:8180/trace`:

| # | Check | Expected |
|---|-------|----------|
| 1 | Page loads without JS errors | No console errors (open DevTools → Console) |
| 2 | Project dropdown populates | Shows projects with session counts |
| 3 | Session dropdown populates | Shows sessions sorted by timestamp |
| 4 | Turn spine renders | Turn rows with prompt text, stats badges |
| 5 | Expand turn | Click turn → event bars appear, color-coded |
| 6 | Collapse turn | Click again → bars hide |
| 7 | Click event bar | Right panel shows Summary tab with structured data |
| 8 | Switch to Raw tab | Full JSON rendered with json-viewer |
| 9 | Copy button | Copies JSON to clipboard |
| 10 | Error events | Red bar color + "⚠ errors" badge on turn |
| 11 | Delegation ▶ | Click ▶ → child session events load inline |
| 12 | View toggle | Click "Events" → goes to `/`, click "Trace" → back |
| 13 | Context preservation | Switching views keeps same project/session |
| 14 | Polling | Leave open during active session → new events appear |
| 15 | Empty session | Shows "Empty session — no events" |

- [ ] **Step 4: Final commit**

```bash
cd app-log-viewer && git add -A && git status
# If there are any uncommitted changes:
# git commit -m "chore: final trace view cleanup"
```

---

## Summary

| Task | What it builds | Files changed |
|------|---------------|---------------|
| 1 | Flask `/trace` route | server.py, trace.html (placeholder), test_trace_route.py |
| 2 | Delegation preview text | log_reader.py, test_log_reader.py |
| 3 | Full template + CSS + stubs | trace.html, trace.css, trace-tree.js (stub), detail-panel.js (stub) |
| 4 | Session picker + turn detection | trace-app.js |
| 5 | Turn spine + event bars | trace-tree.js |
| 6 | Detail panel with tabs | detail-panel.js |
| 7 | Error states + parallel groups | trace-tree.js, trace-app.js |
| 8 | View toggle | index.html |
| 9 | Backend integration tests | test_trace_route.py |
| 10 | End-to-end verification | (manual) |

---

## Known Gaps (Address Post-Implementation)

These items are specified in the design but deferred from this plan to keep v1 scope clean. Each is a small follow-up task:

1. **Date range selector in trace header** — The spec lists a date range indicator in the header. The event list view has one. For v1, the trace view omits it since users typically navigate to a specific session. Add in a follow-up if users find session discovery difficult.

2. **"Running..." state for in-progress delegations** — When `delegate:agent_spawned` has no matching `delegate:agent_completed`, the event bar should show a spinner or "running..." indicator. The current implementation shows a normal delegation bar. Requires matching spawned/completed pairs within each turn.

3. **Token usage parsing accuracy** — The `buildTurns` function extracts token counts from `llm:response` preview text by regex-matching "NNN tokens". This is approximate — the preview format may vary by provider. A more robust approach would enrich the lightweight event list to include structured token data for LLM events.

4. **Turn detection unit tests** — The spec calls for unit tests that "feed known event sequences, assert correct turn boundaries." Since turn detection is client-side JS and the project has no JS test framework, these are not included. Options: (a) add a minimal JS test runner, (b) duplicate the algorithm in Python for testing, (c) test via browser automation.
