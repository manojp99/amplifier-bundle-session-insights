# session-insights

An Amplifier bundle for deep session performance analysis. It answers the question "where did the time go?" for any Amplifier session — turn-by-turn timing, LLM call durations, tool latency breakdowns, agent delegation costs, and bottleneck rankings. Analysis recurses into child sessions automatically.

## Structure

```
amplifier-bundle-session-insights/
├── bundle.md                          # Thin bundle: inherits foundation, includes own behavior
├── behaviors/
│   └── session-insights.yaml          # Wires tool, agent, and context
├── agents/
│   └── session-performance-analyst.md # Reasoning agent for timing analysis
├── context/
│   └── instructions.md               # Awareness pointer injected into root sessions
├── modules/
│   └── tool-timing-analysis/          # Python module — pure analysis engine
│       ├── pyproject.toml
│       └── amplifier_module_tool_timing_analysis/
│           ├── __init__.py            # mount() + TimingAnalysisTool
│           ├── analyzer.py            # Pure analysis engine (no file I/O)
│           ├── parser.py              # Event parsing utilities
│           └── resolver.py            # Filesystem I/O (isolated here)
└── docs/
    └── TIMING_GUIDE.md               # Event types and duration computation reference
```

## How it works

The bundle exposes a single tool (`timing_analysis`) and one specialist agent (`session-performance-analyst`). When a user asks why a session is slow or wants a timing breakdown, the root agent delegates to `session-performance-analyst`, which calls `timing_analysis`, receives a pre-computed JSON result, and presents it as a structured report.

The tool does all the heavy lifting. It reads `events.jsonl` from a session directory, segments events into turns, pairs `llm:request`/`llm:response` events, pairs `tool:pre`/`tool:post` events by `tool_call_id`, follows `delegate:agent_spawned` events to recurse into child sessions, and returns a fully computed timing tree. The agent interprets and summarizes — it does not parse events itself.

## Using the bundle

Include `session-insights` in your Amplifier configuration:

```yaml
includes:
  - bundle: git+https://github.com/your-org/amplifier-bundle-session-insights@main
```

The bundle inherits from `amplifier-foundation`. Once loaded, the `timing_analysis` tool and `session-performance-analyst` agent are available in every session.

**Typical triggers for the agent:**
- "Why is my session slow?"
- "What's taking so long in this session?"
- "Break down the timing of session X"
- "Which tools are slowest?"
- "How much time is spent waiting on LLM calls?"

The root agent will delegate to `session-insights:session-performance-analyst` automatically. Do not attempt timing analysis in the root agent — the context instructions make this explicit.

## The timing_analysis tool

**Tool name exposed to the LLM:** `timing_analysis`

### Parameters

| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| `path` | string | if no `session_id` | Direct path to the session directory (preferred — avoids project scan) |
| `session_id` | string | if no `path` | Session ID to analyze |
| `project_slug` | string | with `session_id` | Project directory name under `~/.amplifier/projects/` |
| `max_depth` | integer | no | Recursion depth for child sessions. Default 3, max 4. Set to 1 for parent-only. |

Provide either `path` or `session_id` + `project_slug`. `path` is preferred.

### Output shape

The tool returns a JSON object:

```json
{
  "session_id": "abc123",
  "name": "My Session",
  "path": "/path/to/session",
  "summary": {
    "turn_count": 5,
    "total_events": 312,
    "tree_events": 890,
    "tree_agents": 3,
    "llm_calls": 8,
    "tree_llm_calls": 14,
    "tool_calls": 22,
    "tree_tool_calls": 41,
    "total_input_tokens": 45000,
    "total_output_tokens": 8200
  },
  "timing": {
    "wall_clock_s": 142.0,
    "active_s": 118.3,
    "idle_s": 23.7
  },
  "time_budget": {
    "llm_s": 68.4,   "llm_pct": 57.8,
    "tools_s": 31.2,  "tools_pct": 26.4,
    "delegation_s": 12.1, "delegation_pct": 10.2,
    "overhead_s": 6.6,   "overhead_pct": 5.6
  },
  "bottlenecks": [
    {
      "rank": 1,
      "duration_s": 14.2,
      "pct_of_active": 12.0,
      "event_type": "llm:response",
      "description": "LLM call — anthropic (iteration 2)",
      "turn_index": 3,
      "turn_prompt": "Analyze this codebase..."
    }
  ],
  "turns": [
    {
      "index": 0,
      "prompt": "What is the architecture?",
      "duration_s": 22.4,
      "time_budget": { "llm_s": 12.1, "llm_pct": 54.0, ... },
      "llm_calls": [ { "iteration": 1, "duration_s": 12.1, "model": "claude-opus-4-5", ... } ],
      "tool_calls_summary": { "count": 4, "total_s": 6.2, "by_tool": [...] },
      "delegations": [
        {
          "agent": "code-navigator",
          "session_id": "child-xyz",
          "duration_s": 8.1,
          "depth": 1,
          "summary": { ... }
        }
      ]
    }
  ],
  "depth_limit_hit": false,
  "max_depth_used": 2
}
```

`bottlenecks` contains up to 10 entries ranked by duration. `turns[].delegations[]` recurse up to `max_depth`. When the depth limit is reached, `depth_limited: true` is set on the delegation entry rather than recursing further.

Output is budgeted for LLM context: no raw event payloads, tool calls summarized by name, turn prompts truncated to 100 characters.

## The session-performance-analyst agent

**Model role:** `reasoning`

This agent is authoritative for session performance questions. It invokes `timing_analysis`, interprets the result, and produces a structured report covering:

1. Session overview (name, duration, turn count, agents involved)
2. Where time goes (the time budget percentages)
3. Top bottlenecks (3-5 slowest steps with context)
4. Turn-by-turn highlights (only the interesting ones)
5. Recommendations (actionable — e.g., model swap, reduce round trips)

For adjacent needs (conversation content, transcript repair, event-level investigation), it delegates to `foundation:session-analyst`.

## Development

### Module install

```bash
cd modules/tool-timing-analysis
pip install -e ".[dev]"
# or with uv:
uv pip install -e ".[dev]"
```

The module has no runtime dependencies beyond the standard library. Dev dependencies are `pytest` and `pytest-asyncio`.

### Running tests

```bash
cd modules/tool-timing-analysis
pytest
```

71 tests across 5 files:

| File | Covers |
|------|--------|
| `test_parser.py` | Event classification, timestamp parsing, turn detection, tool pairing, delegation extraction |
| `test_analyzer.py` | Session analysis, turn analysis, bottleneck collection, time budget computation |
| `test_resolver.py` | Path resolution, event and metadata file reading |
| `test_integration.py` | Full pipeline: events through to timing tree output |
| `test_mount.py` | Tool mount, input validation, error handling |

### Module design

The analysis engine (`analyzer.py`) is pure — it takes lists of event dicts and returns a dict. No file I/O. Child session loading is injected via a `child_resolver` callable:

```python
def child_resolver(sub_session_id: str) -> list[dict] | None:
    ...

result = analyze_session(
    events=events,
    metadata=metadata,
    child_resolver=child_resolver,
    max_depth=3,
)
```

This makes the engine independently testable with synthetic data. All filesystem operations are isolated in `resolver.py`. The tool (`__init__.py`) is the only place that wires the two together.

### Event types

See `docs/TIMING_GUIDE.md` for the full reference on which events are used, how durations are computed, and how recursion works.

## Session data location

Sessions are stored at:
```
~/.amplifier/projects/<project_slug>/sessions/<session_id>/
```

Each session directory contains `events.jsonl` (one JSON event per line) and `metadata.json`. Child sessions live in the same `sessions/` directory and are discovered from `delegate:agent_spawned` events.
