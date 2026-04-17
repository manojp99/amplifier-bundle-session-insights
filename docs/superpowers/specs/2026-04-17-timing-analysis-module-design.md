# Amplifier Tool Module: tool-timing-analysis Design

## Goal

Build an Amplifier tool module that performs deep, recursive timing analysis on Amplifier sessions — doing all the heavy lifting so that `foundation:session-analyst` (or any consuming agent) can invoke a single tool call and get a fully pre-computed timing breakdown.

## Background

Amplifier sessions generate `events.jsonl` files with potentially thousands of events across a tree of parent/child agent sessions. Understanding "where did time go?" currently requires manual analysis — parsing JSONL, computing timestamp diffs, resolving child sessions across directories, and building hierarchical breakdowns.

The existing `amplifier-app-log-viewer` provides a flat event list and the new trace viewer provides visual navigation, but neither offers a programmatic, agent-consumable timing analysis. `foundation:session-analyst` needs structured data it can reason over, not raw events it has to parse.

The primary consumer is `foundation:session-analyst`. The trace viewer UI could also consume the same analysis via an API endpoint in the future.

## Approach

Build a standalone Amplifier tool module (`tool-timing-analysis`) that reads session event data from `~/.amplifier/projects/`, parses the full event tree recursively, and returns a pre-computed JSON structure with timing breakdowns, bottleneck rankings, and per-turn/per-agent summaries.

### Design Principles (from Crusty Old Engineer Review)

1. **One operation, not five.** The agent slices the data. The tool computes it all in one pass.
2. **Accept either a direct path or session_id + project_slug.** Direct path is cheap. Session ID requires scanning 265+ project directories — don't hide that cost.
3. **Core logic takes a list of events, not a file path.** File reading is a thin wrapper. This is the difference between testable and untestable.
4. **Always have a depth limit** (default 3, max 4). Report `depth_limit_hit: true` when truncated.
5. **Budget output size for LLM context windows.** Don't nest raw payloads. Compute durations, summarize tool calls, drop raw events.
6. **Reuse existing code** — `log_reader.py` for I/O, `session_scanner.py` for session resolution. Don't reinvent.

## Architecture

### Module Structure

```
modules/tool-timing-analysis/
├── pyproject.toml
├── amplifier_module_tool_timing_analysis/
│   ├── __init__.py          # mount() + TimingAnalysisTool class
│   ├── analyzer.py          # Core logic: takes events → returns timing tree
│   ├── parser.py            # Turn detection, event classification, duration computation
│   └── resolver.py          # Session ID → path resolution (thin wrapper)
└── tests/
    ├── test_mount.py        # mount() contract tests
    ├── test_analyzer.py     # Core logic tests with synthetic events
    ├── test_parser.py       # Turn detection, duration computation
    └── test_resolver.py     # Session path resolution
```

### Key Files

**`__init__.py`** — The `mount()` function and `TimingAnalysisTool` class. Follows the Amplifier module contract: registers the tool with `coordinator.mount("tools", tool, name="timing_analysis")`.

**`analyzer.py`** — The core logic. Entry point: `analyze_session(events, child_resolver=None, max_depth=3)`. Takes a list of event dicts (already parsed from JSONL). Returns the full timing tree as a dict. The `child_resolver` is an optional callable `(session_id) → list[event_dicts]` for loading child session events — this is how we decouple from the filesystem for testing.

**`parser.py`** — Pure functions:

- `detect_turns(events)` → list of Turn objects (`prompt:submit` → `prompt:complete` boundaries)
- `compute_event_durations(events)` → list of `(event, duration_ms)` pairs
- `classify_event(event)` → category string (`llm`, `tool`, `delegation`, `prompt`, `content`, `provider`, `other`)
- `extract_delegation_info(event)` → `{agent, sub_session_id, ...}` or `None`

**`resolver.py`** — Thin wrapper:

- `resolve_session_path(session_id, project_slug, projects_dir)` → Path
- `read_session_events(path)` → list of event dicts

## Components

### Tool Interface

```json
{
  "name": "timing_analysis",
  "description": "Perform deep recursive timing analysis on an Amplifier session. Returns a fully pre-computed breakdown of where time was spent — turns, LLM calls, tool calls, delegations, and bottlenecks. All heavy lifting is done by the tool; the agent just consumes the structured result.",
  "input_schema": {
    "type": "object",
    "properties": {
      "session_id": {
        "type": "string",
        "description": "Session ID to analyze. Requires project_slug for path resolution."
      },
      "project_slug": {
        "type": "string",
        "description": "Project slug (from /api/projects or filesystem). Required when using session_id."
      },
      "path": {
        "type": "string",
        "description": "Direct path to the session directory (contains events.jsonl). Preferred over session_id — avoids expensive project scan."
      },
      "max_depth": {
        "type": "integer",
        "description": "Maximum depth for recursive child session analysis. Default 3, max 4. Set to 1 for parent-only analysis.",
        "default": 3
      }
    }
  }
}
```

Exactly one of `path` or `session_id + project_slug` must be provided.

### Event Types Used

From verified real data (validated against 30 real sessions in the trace viewer spec):

| Category | Events | Usage |
|----------|--------|-------|
| Turn boundaries | `prompt:submit` (start), `prompt:complete` (end) | Turn detection |
| LLM | `llm:request`, `llm:response` | LLM call timing, token counts |
| Tools | `tool:pre`, `tool:post` | Tool call timing |
| Delegation | `delegate:agent_spawned`, `delegate:agent_completed` | Child session correlation |
| Session lifecycle | `session:start`, `session:end`, `session:resume`, `session:fork` | Wall clock, idle detection |
| Provider | `provider:request`, `provider:retry` | Provider-level timing (raw display only) |
| Execution | `execution:start`, `execution:end` | Turn lifecycle markers |

### Duration Computation

Duration for an event = time until the next event in the same session. This is the "wall clock time this event was the active thing."

Special cases:

- **Last event in a turn**: duration = 0 (or use ts difference to `prompt:complete`)
- **Events at turn boundaries**: never cross turn boundaries — idle time between turns is excluded from active duration
- **`llm:response` events with `data.duration_ms`**: use that field directly (more accurate than ts diff)

### Child Session Resolution

When `delegate:agent_spawned` events are found:

1. Extract `sub_session_id` from the event data
2. Resolve the child's `events.jsonl` path: `projects/<slug>/sessions/<sub_session_id>/events.jsonl` (child session ID is the directory name, in the same project directory)
3. Load and parse the child's events
4. Recursively analyze with `depth + 1` (up to `max_depth`)
5. If `max_depth` is hit, set `depth_limit_hit: true` and stop recursing

### Idle Time Detection

Sessions can have long gaps between turns (user went to lunch, session was resumed hours later). Active time = sum of turn durations. Idle time = wall clock − active time. If idle time > 60s, include `idle_note` explaining the gap.

## Data Flow

```
Agent calls timing_analysis(path="..." or session_id+project_slug)
     │
     ▼
resolver.py: resolve path → read events.jsonl → list of event dicts
     │
     ▼
parser.py: detect_turns(events) → list of Turn objects
           compute_event_durations(events) → (event, duration_ms) pairs
           classify_event(event) → category strings
           extract_delegation_info(event) → delegation metadata
     │
     ▼
analyzer.py: analyze_session(events, child_resolver, max_depth)
     │
     ├── For each turn:
     │   ├── Compute turn duration, time budget (llm/tools/delegation/overhead)
     │   ├── Summarize LLM calls (individual, with duration + provider)
     │   ├── Summarize tool calls (aggregated by tool name)
     │   └── For each delegation:
     │       ├── child_resolver(sub_session_id) → child events
     │       └── Recurse: analyze_session(child_events, ..., depth+1)
     │
     ├── Compute session-level summaries (totals, tree totals)
     ├── Compute time budget (llm/tools/delegation/overhead percentages)
     ├── Rank bottlenecks (top 10 session-wide by duration)
     └── Detect idle time
     │
     ▼
Return: fully computed JSON dict → agent consumes directly
```

## Output Schema

```json
{
  "session_id": "e6c83ce4-3f10-45fa-a6d3-652bd72761a8",
  "name": "Reviewing Workspace Redesign Plan",
  "path": "/Users/.../.amplifier/projects/.../sessions/e6c83ce4.../",

  "timing": {
    "wall_clock_s": 590171.0,
    "active_s": 408.9,
    "idle_s": 589762.1,
    "idle_note": "Session resumed after 136m gap between turns"
  },

  "summary": {
    "turn_count": 39,
    "total_events": 220,
    "tree_events": 11218,
    "tree_agents": 29,
    "llm_calls": 21,
    "tree_llm_calls": 1078,
    "tool_calls": 19,
    "tree_tool_calls": 1193
  },

  "time_budget": {
    "llm_s": 169.7,
    "llm_pct": 41.5,
    "tools_s": 20.4,
    "tools_pct": 5.0,
    "delegation_s": 212.5,
    "delegation_pct": 52.0,
    "overhead_s": 6.4,
    "overhead_pct": 1.6
  },

  "depth_limit_hit": false,
  "max_depth_used": 2,

  "bottlenecks": [
    {
      "rank": 1,
      "duration_s": 146.5,
      "pct_of_active": 35.8,
      "event_type": "delegate:agent_spawned",
      "description": "Delegated to canvas-expert — code analysis",
      "turn_index": 0,
      "turn_prompt": "Last line in the terminal is cut off...",
      "agent_path": "root",
      "session_id": "e6c83ce4..."
    }
  ],

  "turns": [
    {
      "index": 0,
      "prompt": "Last line in the terminal is cut off from the screen...",
      "ts_start": "2026-03-24T17:37:45.000Z",
      "ts_end": "2026-03-24T17:40:42.000Z",
      "duration_s": 177.0,
      "is_active": false,

      "time_budget": {
        "llm_s": 27.5,
        "llm_pct": 15.5,
        "tools_s": 0.04,
        "tools_pct": 0.0,
        "delegation_s": 146.5,
        "delegation_pct": 82.8,
        "overhead_s": 3.0,
        "overhead_pct": 1.7
      },

      "llm_calls": [
        {"iteration": 1, "duration_s": 9.66, "provider": "anthropic"},
        {"iteration": 2, "duration_s": 7.14, "provider": "anthropic"}
      ],

      "tool_calls_summary": {
        "count": 3,
        "total_s": 0.04,
        "by_tool": [
          {"tool": "edit_file", "count": 1, "total_s": 0.016},
          {"tool": "read_file", "count": 1, "total_s": 0.011},
          {"tool": "delegate", "count": 1, "total_s": 0.009}
        ]
      },

      "delegations": [
        {
          "agent": "canvas-cli-dev:canvas-expert",
          "session_id": "0000000000000000-..._canvas-expert",
          "duration_s": 146.5,
          "success": true,
          "depth": 1,

          "summary": {
            "turn_count": 1,
            "total_events": 64,
            "llm_calls": 4,
            "tool_calls": 7,
            "llm_s": 138.6,
            "llm_pct": 95.7,
            "tools_s": 0.46,
            "tools_pct": 0.3
          },

          "bottlenecks": [
            {
              "rank": 1,
              "duration_s": 108.8,
              "event_type": "llm:request",
              "description": "LLM call — code analysis"
            }
          ],

          "tool_calls_summary": {
            "count": 7,
            "total_s": 0.46,
            "by_tool": [
              {"tool": "read_file", "count": 4, "total_s": 0.22},
              {"tool": "grep", "count": 2, "total_s": 0.15},
              {"tool": "glob", "count": 1, "total_s": 0.09}
            ]
          },

          "turns": [
            {
              "index": 0,
              "prompt": "Survey the authentication module...",
              "duration_s": 144.9,
              "llm_calls": [],
              "tool_calls_summary": {},
              "delegations": []
            }
          ]
        }
      ]
    }
  ]
}
```

### Output Size Budget

The output is designed for LLM context consumption:

- **No raw event payloads.** Only computed summaries.
- **Tool calls are summarized** (`tool_calls_summary`), not listed individually unless ≤10.
- **LLM calls are listed individually** (they're the expensive ones and there are typically fewer).
- **Bottlenecks are capped at 10 per level.** Top 10 session-wide, top 5 per turn, top 3 per child agent.
- **Turn prompts truncated to 100 chars.**
- **Estimated output: ~2–5KB for a simple session, ~15–30KB for a complex one with 30+ agents.** Well within LLM context budgets.

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Neither `path` nor `session_id + project_slug` provided | Error: "Provide either path or session_id + project_slug" |
| `session_id` provided without `project_slug` | Error: "project_slug is required when using session_id" |
| Session directory does not exist | Error: "Session not found at path: ..." |
| `events.jsonl` is empty or missing | Return minimal result with `turn_count: 0`, `total_events: 0` |
| Child session directory not found | Skip child, include in result as `{"agent": "...", "error": "child session not found"}` |
| Malformed event (unparseable JSON line) | Skip line, increment `parse_errors` counter in result |
| `max_depth` exceeds 4 | Clamp to 4, set `depth_limit_hit: true` |
| Very large session (100k+ events) | Process all events — the output is always summarized, not raw. No event payloads in output. |
| `delegate:agent_spawned` without matching `delegate:agent_completed` | Mark delegation as `"success": null` (in progress or interrupted) |

## Integration with Session-Analyst

`foundation:session-analyst` uses this tool like:

```
Agent sees: "Analyze timing for session abc123"
Agent calls: timing_analysis(path="/Users/.../.amplifier/projects/.../sessions/abc123/")
Agent receives: fully computed JSON tree
Agent interprets: "The session spent 82% of time waiting on canvas-expert,
                   which had a single 1m49s LLM call. Recommendation: use a
                   faster model for code analysis tasks."
```

The agent adds interpretation and recommendations. The tool provides the data.

## Testing Strategy

**`test_parser.py`** — Pure function tests with synthetic events:

- `detect_turns()` with 0, 1, N turns, turns without `prompt:submit` (preamble events), turns without `prompt:complete` (active session)
- `compute_event_durations()` with known timestamp sequences, events with `data.duration_ms`, single-event sessions
- `classify_event()` for all event type categories
- `extract_delegation_info()` for `delegate:agent_spawned`, `delegate:agent_completed`, self-delegations, non-delegation events

**`test_analyzer.py`** — Core logic tests using synthetic events and mock `child_resolver`:

- Single-turn session, multi-turn session
- Session with delegations at depth 1, depth 2, depth 3
- `max_depth` limit enforcement and `depth_limit_hit` flag
- Bottleneck ranking correctness
- Time budget arithmetic (percentages sum to ~100%)
- Idle time detection (gap > 60s between turns)
- Missing child sessions (child_resolver returns None)
- Sessions with no `prompt:submit` events

**`test_resolver.py`** — Filesystem integration tests:

- `resolve_session_path()` with valid project_slug + session_id
- `read_session_events()` with real and empty `events.jsonl` files
- Missing session directory error handling

**`test_mount.py`** — Module contract tests:

- `mount()` registers a tool named `timing_analysis`
- Tool accepts the documented input schema
- Tool returns structured output matching the output schema

## Decisions (Closed Questions)

| Question | Decision | Rationale |
|----------|----------|-----------|
| Multiple operations vs. single? | Single operation | All operations need the same parse. The split is cosmetic and costs maintenance surface. |
| Session comparison? | Deferred to v2 | YAGNI for v1. |
| Token cost estimation (dollars)? | Out of scope | Just token counts. Cost calculation requires pricing data that changes. |
| Transcript analysis? | Out of scope | This module is timing-only. Conversation content analysis is a separate concern. |
| API endpoint in log viewer? | Out of scope for v1 | Module reads from filesystem directly. API integration is a future enhancement. |
| Historical trending? | Out of scope | Single-session analysis only. Cross-session aggregation is a different tool. |

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Module framework | Amplifier module (tool type) |
| Language | Python 3.11+ |
| Dependencies | None beyond amplifier-core (peer) |
| Build | hatchling |
| Tests | pytest + pytest-asyncio |