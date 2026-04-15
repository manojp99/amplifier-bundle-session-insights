# Amplifier Session Trace Viewer Design

## Goal

Add a parallel "Trace View" to the existing `amplifier-app-log-viewer` Flask application that provides a richer debugging experience by organizing session events into a turn-based spine with collapsible agent delegation trees and a detail panel.

## Background

The existing log viewer (`amplifier-app-log-viewer`) is a solid debugging tool styled after Chrome DevTools' Network tab — a flat event list with a detail pane. But Amplifier sessions are trees, not flat lists. A session can spawn child agents, which spawn grandchildren, run in parallel, and return results. The flat list loses this structure.

Key gaps the trace viewer addresses:

1. **No turn structure** — events are a flat stream with no grouping by user turn
2. **No agent hierarchy** — parent/child sessions are text in a dropdown, not a visual tree
3. **No duration/timing visibility** — can't see bottlenecks or parallelism
4. **No conversation context** — `transcript.jsonl` exists but has no API endpoint

The existing flat event list view at `/` remains untouched. The trace view is an additive, optional view at `/trace`.

## Approach

Build inside the existing `amplifier-app-log-viewer` repository (https://github.com/microsoft/amplifier-app-log-viewer) as a parallel view. This reuses the proven Flask backend (session scanning, byte-offset seeking, event pagination, HTTP polling) while adding a new frontend with richer visualization.

Design inspiration: Chrome DevTools Performance tab and Perfetto — a turn-based spine with expandable, collapsible trace trees rather than a flat event list.

Key design decisions:

- **Parallel view, not a replacement** — the existing event list view stays untouched at `/`, the trace view lives at `/trace`
- **Turn-based spine** — events grouped by user turns, not shown as a flat stream
- **One-level-at-a-time expansion** — child agent sessions expand on click, grandchildren start collapsed
- **Vanilla JS, no framework, no build step** — matches the existing codebase
- **HTTP polling, not WebSocket/SSE** — reuses the existing proven polling pattern

## Architecture

### File Structure

```
amplifier_app_log_viewer/
├── server.py              ← Add: @bp.route("/trace") → render trace.html
├── log_reader.py          ← Add: read_transcript() for transcript.jsonl
├── templates/
│   ├── index.html         ← UNTOUCHED (existing event list view)
│   └── trace.html         ← NEW: trace view template
├── static/
│   ├── app.js             ← UNTOUCHED
│   ├── trace/             ← NEW directory
│   │   ├── trace-app.js   ← Main TraceViewer class (session picker + turn spine)
│   │   ├── trace-tree.js  ← Collapsible event tree renderer
│   │   ├── detail-panel.js← Right panel detail renderer
│   │   └── trace.css      ← Trace-specific styles
│   ├── style.css          ← UNTOUCHED
│   └── tokens.css         ← SHARED (reuse design tokens)
```

### Backend Changes

| Change | Description |
|--------|-------------|
| New route: `GET /trace` | Serves `trace.html` template |
| New API: `GET /api/session/<id>/transcript` | **v2 deliverable.** Returns `transcript.jsonl` data (not currently exposed). Deferred to keep v1 scope clean. |
| All other endpoints | Reused as-is: `/api/projects`, `/api/sessions`, `/api/events/list`, `/api/events/<session_id>/<line_num>`, `/api/events/since` |

### Frontend Components

Three focused JS files instead of one monolith:

- **`trace-app.js`** — Orchestrator. Owns session picker, builds turn list from `/api/events/list`, manages polling via `/api/events/since`, coordinates selection state between spine and detail panel
- **`trace-tree.js`** — Renders the turn spine and collapsible event trees. Handles expand/collapse, child session fetching, color coding, bar width proportional to duration
- **`detail-panel.js`** — Right panel. Fetches full event on click via byte-offset O(1) access. Two tabs in v1: Summary, Raw JSON. Context tab deferred to v2.

### View Toggle

A tab pair in the shared header: **Events** (links to `/`) and **Trace** (links to `/trace`). Both preserve the selected project/session in URL query params so switching views keeps context.

## Data Flow

### Lightweight Event List Fields

The lightweight event list from `/api/events/list` returns the following fields per event: `line_num`, `byte_offset`, `ts`, `event` (type), `lvl` (level), `preview` (truncated text), and `source`. The turn builder uses `event` type for categorization, `ts` for timing, `lvl` for error detection, and `preview` for prompt text extraction.

### Turn Detection

Turns are detected client-side from the event list returned by `/api/events/list`. A turn starts at `prompt:user` and includes everything until the next `prompt:user` or session end.

Event sequence within a turn:

```
prompt:user              ← Turn N starts
llm:request              ← Agent thinking
llm:response             ← Agent responds (has token usage + duration_ms)
tool:execute             ← Tool call (repeats)
tool:result              ← Tool result (repeats)
delegate:agent_spawned   ← Child session started (has sub_session_id, parallel_group_id)
delegate:agent_completed ← Child returned (has sub_session_id, status)
content_block:*          ← Response streaming
prompt:user              ← Turn N+1 starts
```

> **NOTE:** Event type names must be verified against actual events.jsonl before implementation. The names used here (`prompt:user`, `tool:execute`, `tool:result`, `delegate:agent_spawned`, `delegate:agent_completed`) are based on initial investigation and may differ in the actual data. The first implementation task should be to catalog real event types.

### Turn Data Structure

Built client-side from the lightweight event list (no full payloads needed):

```js
Turn {
  index: 1,
  startEvent: 0,
  endEvent: 47,
  startTs: "2026-04-15T10:22:31.000Z",
  endTs: "2026-04-15T10:23:13.500Z",
  durationMs: 42500,
  userPrompt: "Refactor the auth module",   // from prompt:user preview
  eventCount: 48,
  llmCalls: 2,                              // count of llm:request
  toolCalls: 5,                             // count of tool:execute
  delegations: [                            // from delegate:agent_spawned
    {
      agent: "foundation:explorer",
      subSessionId: "abc_foundation-explorer",
      status: "success",
      parallelGroupId: "pg_001"
    },
    {
      agent: "foundation:zen-architect",
      subSessionId: "abc_foundation-zen-architect",
      status: "success",
      parallelGroupId: "pg_001"
    }
  ],
  tokenUsage: { input: 4200, output: 2800 },  // summed from llm:response previews
  hasErrors: false
}
```

### Child Session Correlation

`delegate:agent_spawned` events contain `sub_session_id` — the child session's directory name. When the user clicks ▶ to expand a delegation:

1. Call `/api/events/list?session=<sub_session_id>` to get the child's events
2. Parse the child's events into turns (same algorithm)
3. Render nested under the parent delegation row, indented one level
4. If the child itself has delegations, those appear collapsed (▶) — **one level at a time**. Multiple levels can be simultaneously expanded — expanding a delegation shows its children collapsed, but previously expanded delegations stay open.

`parallel_group_id` groups delegations that were spawned together (parallel dispatch). These are visually grouped in the trace.

### Event Detail Fetch

Clicking any event bar fetches the full event via `/api/events/<session_id>/<line_num>?byte_offset=X` — O(1) access regardless of file size. The detail panel renders the full payload.

## Components

### Turn Spine (Left Panel, 40% Width)

Each turn is a collapsible row showing:

- User prompt preview (truncated)
- Summary stats: agent count, tool call count, duration, token usage
- Error badge if any events have `lvl: "error"`

Expanding a turn reveals the event trace:

- Events as horizontal bars, width proportional to duration (computed from `ts` differences). Bar width is proportional to the total turn duration (turn duration = 100% container width). Zero-duration events get a minimum width of 4px.
- Color coding: LLM calls = purple, tools = orange, delegations = blue, errors = red, completion = green. Error events change bar color entirely to red (`#da3633`), replacing the default category color.
- `delegate:agent_spawned` rows have ▶ chevrons for one-level-at-a-time expansion
- Expanded child events connected by a left border accent to their parent delegation

### Detail Panel (Right Panel, 60% Width)

V1 ships with two tabs (Summary and Raw). The Context tab is a v2 deliverable — it requires the `/api/session/<id>/transcript` endpoint which is also deferred.

| Tab | Content | Version |
|-----|---------|---------|
| **Summary** | Structured view: event type, duration, input/output, token usage, session context | v1 |
| **Raw** | Full JSON with syntax highlighting (reuse existing `json-viewer.js`) | v1 |
| **Context** | Which agent, which parent, which root session, full delegation chain | **v2** |

### Header (Shared)

- Project dropdown
- Session dropdown
- Date range indicator
- View toggle tabs: Events (existing) / Trace (new)
- Switching views preserves selected project/session via URL query params

## Real-Time Behavior

### Polling

Reuses the existing polling pattern: `/api/events/since?session=X&position=<byte_offset>` every 2 seconds. Same mechanism as the current viewer — no additional backend overhead.

### Session States

| State | Appearance | Behavior |
|-------|-----------|----------|
| **Completed** | All turns collapsed with summary stats | Static, no polling |
| **Active (between turns)** | Past turns collapsed, waiting indicator | Polling, no new events arriving |
| **Active (mid-turn)** | Current turn open and growing | New events appear with a simple CSS opacity transition (200ms fade-in). No complex DOM animations. |

### Mid-Turn Growth

When the session is active and events arrive via poll:

1. `prompt:user` — a new turn row appears at the bottom with a pulsing "active" indicator
2. `llm:request` / `llm:response` — purple bars appear/complete in the trace, width set from `duration_ms`
3. `tool:execute` / `tool:result` — orange bars appear/complete
4. `delegate:agent_spawned` — blue bar with agent name, shows "running..." state
5. `delegate:agent_completed` — blue bar gets completion indicator, chevron (▶) becomes expandable
6. Next `prompt:user` — current turn "settles" (active indicator removed, final stats computed)

### Child Session Polling

Child sessions are **not** polled automatically. Only the root/parent session is polled. Child events are fetched on-demand when the user expands a delegation. This keeps polling cost O(1) regardless of delegation depth.

## Error Handling

| Case | Handling |
|------|---------|
| Events with `lvl: "error"` | Red accent bar + warning icon in trace. Turn summary shows error badge with count |
| Failed delegation (`delegate:agent_completed` with error status) | Delegation bar turns red instead of green |
| Tool result containing error | Red accent on `tool:result` bar. Error message shown prominently above raw JSON in detail panel |
| Session with no `prompt:user` (background/automated) | Entire session treated as one turn, labeled "Session start" |
| Child session still running | `delegate:agent_spawned` without matching `delegate:agent_completed` — shows "running..." with spinner |
| Parallel delegations | Multiple `delegate:agent_spawned` sharing `parallel_group_id` — rendered as adjacent rows with a shared left border accent (2px solid, same color) and a small "parallel" label on the first row of the group |
| Self-delegation (`_self` suffix in session ID) | Labeled "self-delegation" instead of agent name |
| Very long tool output (100k+ tokens) | Detail panel shows truncated preview with "Show full" button |
| Session with zero events | "Empty session" placeholder |
| Orphaned child session (parent not found) | Renders normally with "Parent session not found" note |
| Large sessions (hundreds of turns) | Deferred to v2. V1 renders all turn summary rows (lightweight DOM — just a div per turn). Full virtual scrolling added if performance testing shows it's needed. |

## Testing Strategy

- **Unit tests** for turn detection algorithm — feed known event sequences, assert correct turn boundaries, delegation extraction, and stat computation
- **Backend tests** for the new `/api/session/<id>/transcript` endpoint — assert correct JSONL parsing and response format
- **Integration tests** using real session data files from `~/.amplifier/projects/` — load, parse, verify the trace renders without errors
- **Edge case fixtures** — sessions with no `prompt:user`, parallel delegations, deeply nested children, self-delegations, error states
- **Manual testing** with live sessions — run the viewer alongside `amplifier-app-cli` and verify real-time turn growth and event animation

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Existing Flask app + one new route + one new API endpoint |
| Frontend | Vanilla JavaScript (3 files), no framework, no build step |
| CSS | New `trace.css` + shared `tokens.css` |
| JSON rendering | Existing `json-viewer.js` library |
| Real-time updates | HTTP polling (existing `/api/events/since`) |

## Explicitly Out of Scope

- Cross-session search or analytics
- Token cost estimation (dollar amounts)
- Export to HTML/PDF
- Session diff/comparison
- WebSocket/SSE (HTTP polling is proven and sufficient)
- Modifying the existing event list view at `/`
- Build tooling or frontend framework adoption

## Decisions (Closed Questions)

- **Keyboard navigation:** Deferred to v2. No keyboard shortcuts in v1.
- **Polling interval:** Keep 2s, matching the existing viewer. Not configurable in v1.
- **Expanded turn state persistence:** Not persisted in v1. Expanding/collapsing is ephemeral — reloading resets all turns to collapsed. localStorage persistence deferred to v2.
