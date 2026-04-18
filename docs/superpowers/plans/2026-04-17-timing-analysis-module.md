# Timing Analysis Module Implementation Plan

> **Execution:** Use the subagent-driven-development workflow to implement this plan.

**Goal:** Build an Amplifier tool module (`tool-timing-analysis`) that performs deep recursive timing analysis on sessions and returns a fully pre-computed JSON timing tree for agent consumption.

**Architecture:** A standalone Python module with 4 files: `resolver.py` reads JSONL from disk, `parser.py` provides pure functions for turn detection / event classification / duration computation, `analyzer.py` orchestrates the recursive analysis, and `__init__.py` exposes the `mount()` contract. Core logic takes lists of event dicts (not file paths) so it's fully testable with synthetic data.

**Tech Stack:** Python 3.11+, hatchling build, pytest + pytest-asyncio for tests, no runtime dependencies beyond amplifier-core (peer).

**Design spec:** `docs/superpowers/specs/2026-04-17-timing-analysis-module-design.md`

---

## Verified Data Model (from real session e6c83ce4)

These are the **actual** field locations verified against real `events.jsonl` files. The implementer must use these exactly:

| Field | Location | Example |
|-------|----------|---------|
| Event type | `event["event"]` | `"prompt:submit"` |
| Timestamp | `event["ts"]` | `"2026-04-07T21:56:41.144+00:00"` |
| Level | `event["lvl"]` | `"INFO"`, `"ERROR"` |
| Session ID | `event["session_id"]` | `"e6c83ce4-..."` |
| LLM duration | `event["duration_ms"]` (TOP-LEVEL, not in data) | `5077` |
| LLM usage | `event["data"]["usage"]` | `{"cache_read": 35332, "input": 3, "output": 201}` |
| LLM provider | `event["data"]["provider"]` | `"anthropic"` |
| LLM model | `event["data"]["model"]` | `"claude-opus-4-6"` |
| User prompt | `event["data"]["prompt"]` | `"open docs/plans/..."` |
| Tool name | `event["data"]["tool_name"]` (on `tool:pre`) | `"read_file"` |
| Tool call ID | `event["data"]["tool_call_id"]` | `"toolu_01KAY..."` |
| Agent name | `event["data"]["agent"]` | `"foundation:explorer"` |
| Sub-session ID | `event["data"]["sub_session_id"]` | `"0000000000000000-d84e..._foundation-session-analyst"` |
| Delegation success | `event["data"]["success"]` (boolean) | `true` |

**Critical:** `duration_ms` on `llm:response` is a **top-level** field (`event["duration_ms"]`), NOT `event["data"]["duration_ms"]`. `tool:post` does NOT have `duration_ms` — tool duration must be computed from ts diff between `tool:pre` and `tool:post` matched by `tool_call_id`.

**Filesystem layout:**
```
~/.amplifier/projects/<project_slug>/sessions/<session_id>/
├── events.jsonl       # Main event stream
├── metadata.json      # Session metadata (name, parent_id, created, etc.)
└── transcript.jsonl   # Conversation transcript (not used by this module)
```

Child sessions live in the **same project directory**: `sessions/<sub_session_id>/events.jsonl`.

---

### Task 1: Project Scaffolding + pyproject.toml

**Files:**
- Create: `modules/tool-timing-analysis/pyproject.toml`
- Create: `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/__init__.py`
- Test: `modules/tool-timing-analysis/tests/__init__.py`
- Test: `modules/tool-timing-analysis/tests/test_mount.py`

**Step 1: Create the test file first**

Create `modules/tool-timing-analysis/tests/test_mount.py`:

```python
"""Tests for module mount contract."""

import pytest
from unittest.mock import AsyncMock, MagicMock


@pytest.mark.asyncio
async def test_mount_registers_tool():
    """mount() must register a tool via coordinator.mount()."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()

    result = await mount(coordinator)

    coordinator.mount.assert_called_once()
    call_args = coordinator.mount.call_args
    assert call_args[0][0] == "tools"

    assert result is not None
    assert "name" in result
    assert "provides" in result


@pytest.mark.asyncio
async def test_tool_has_required_properties():
    """Tool class must have name, description, input_schema, execute."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()

    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]
    assert isinstance(tool.name, str) and tool.name == "timing_analysis"
    assert isinstance(tool.description, str) and len(tool.description) > 20
    assert isinstance(tool.input_schema, dict)
    assert "properties" in tool.input_schema
    assert callable(tool.execute)


@pytest.mark.asyncio
async def test_tool_input_schema_has_required_params():
    """Input schema must have path, session_id, project_slug, max_depth."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()

    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]
    props = tool.input_schema["properties"]
    assert "path" in props
    assert "session_id" in props
    assert "project_slug" in props
    assert "max_depth" in props


@pytest.mark.asyncio
async def test_tool_execute_returns_error_without_path_or_session():
    """Tool must return error when neither path nor session_id is provided."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()

    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]
    result = await tool.execute({})
    assert result.success is False
    assert "path" in result.output.lower() or "session_id" in result.output.lower()
```

Also create empty `modules/tool-timing-analysis/tests/__init__.py`.

**Step 2: Run tests to verify they fail**

```bash
cd modules/tool-timing-analysis && pip install -e ".[dev]" && pytest tests/test_mount.py -v
```
Expected: FAIL — module doesn't exist yet.

**Step 3: Create pyproject.toml**

Create `modules/tool-timing-analysis/pyproject.toml`:

```toml
[project]
name = "amplifier-module-tool-timing-analysis"
version = "0.1.0"
description = "Deep recursive timing analysis for Amplifier sessions"
requires-python = ">=3.11"
license = { text = "MIT" }
dependencies = []

[project.entry-points."amplifier.modules"]
tool-timing-analysis = "amplifier_module_tool_timing_analysis:mount"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["amplifier_module_tool_timing_analysis"]

[tool.pytest.ini_options]
testpaths = ["tests"]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"

[dependency-groups]
dev = [
    "pytest>=9.0.0",
    "pytest-asyncio>=0.23.0",
]
```

**Step 4: Create the module `__init__.py` with mount() and TimingAnalysisTool**

Create `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/__init__.py`:

```python
"""Amplifier tool module for session timing analysis."""

import logging
from typing import Any

from amplifier_core import ToolResult

logger = logging.getLogger(__name__)


class TimingAnalysisTool:
    """Perform deep recursive timing analysis on Amplifier sessions."""

    @property
    def name(self) -> str:
        return "timing_analysis"

    @property
    def description(self) -> str:
        return (
            "Perform deep recursive timing analysis on an Amplifier session. "
            "Returns a fully pre-computed breakdown of where time was spent — "
            "turns, LLM calls, tool calls, delegations, and bottlenecks. "
            "All heavy lifting is done by the tool; the agent just consumes "
            "the structured result."
        )

    @property
    def input_schema(self) -> dict:
        return {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "Session ID to analyze. Requires project_slug.",
                },
                "project_slug": {
                    "type": "string",
                    "description": (
                        "Project slug (directory name under ~/.amplifier/projects/). "
                        "Required when using session_id."
                    ),
                },
                "path": {
                    "type": "string",
                    "description": (
                        "Direct path to the session directory (contains events.jsonl). "
                        "Preferred over session_id — avoids expensive project scan."
                    ),
                },
                "max_depth": {
                    "type": "integer",
                    "description": (
                        "Maximum depth for recursive child session analysis. "
                        "Default 3, max 4. Set to 1 for parent-only."
                    ),
                    "default": 3,
                },
            },
        }

    async def execute(self, input_data: dict[str, Any]) -> ToolResult:
        """Execute timing analysis."""
        path = input_data.get("path")
        session_id = input_data.get("session_id")
        project_slug = input_data.get("project_slug")
        max_depth = min(input_data.get("max_depth", 3), 4)

        if not path and not session_id:
            return ToolResult(
                success=False,
                output="Provide either 'path' (direct session directory) or 'session_id' + 'project_slug'.",
            )

        if session_id and not project_slug:
            return ToolResult(
                success=False,
                output="'project_slug' is required when using 'session_id'.",
            )

        try:
            from .resolver import resolve_and_read
            from .analyzer import analyze_session

            session_path, events, metadata = resolve_and_read(
                path=path,
                session_id=session_id,
                project_slug=project_slug,
            )

            def child_resolver(sub_session_id: str) -> list[dict] | None:
                """Resolve a child session's events from the same project directory."""
                from .resolver import read_session_events
                child_dir = session_path.parent / sub_session_id
                if not child_dir.exists():
                    return None
                return read_session_events(child_dir)

            result = analyze_session(
                events=events,
                metadata=metadata,
                session_path=str(session_path),
                child_resolver=child_resolver,
                max_depth=max_depth,
            )

            return ToolResult(success=True, output=result)

        except FileNotFoundError as e:
            return ToolResult(success=False, output=str(e))
        except Exception as e:
            logger.exception("Timing analysis failed")
            return ToolResult(success=False, output=f"Analysis failed: {e}")


async def mount(coordinator: Any, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """Mount the timing analysis tool."""
    tool = TimingAnalysisTool()
    await coordinator.mount("tools", tool, name=tool.name)
    logger.info("tool-timing-analysis mounted: registered 'timing_analysis'")
    return {
        "name": "tool-timing-analysis",
        "version": "0.1.0",
        "provides": ["timing_analysis"],
    }
```

**Step 5: Run tests to verify mount contract passes**

```bash
cd modules/tool-timing-analysis && pytest tests/test_mount.py -v
```
Expected: 4 tests PASS.

**Step 6: Commit**

```bash
git add modules/tool-timing-analysis/ && git commit -m "feat: scaffold timing-analysis module with mount contract"
```

---

### Task 2: parser.py — Event Classification + Duration Computation

**Files:**
- Create: `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/parser.py`
- Test: `modules/tool-timing-analysis/tests/test_parser.py`

**Step 1: Write the failing tests**

Create `modules/tool-timing-analysis/tests/test_parser.py`:

```python
"""Tests for parser.py — pure functions with synthetic events."""

from amplifier_module_tool_timing_analysis.parser import (
    classify_event,
    compute_event_durations,
    extract_delegation_info,
    parse_timestamp,
    pair_tool_calls,
)


# --- classify_event ---

def test_classify_llm_request():
    assert classify_event({"event": "llm:request"}) == "llm"


def test_classify_llm_response():
    assert classify_event({"event": "llm:response"}) == "llm"


def test_classify_tool_pre():
    assert classify_event({"event": "tool:pre"}) == "tool"


def test_classify_tool_post():
    assert classify_event({"event": "tool:post"}) == "tool"


def test_classify_delegate_spawned():
    assert classify_event({"event": "delegate:agent_spawned"}) == "delegation"


def test_classify_delegate_completed():
    assert classify_event({"event": "delegate:agent_completed"}) == "delegation"


def test_classify_prompt_submit():
    assert classify_event({"event": "prompt:submit"}) == "prompt"


def test_classify_prompt_complete():
    assert classify_event({"event": "prompt:complete"}) == "prompt"


def test_classify_content_block():
    assert classify_event({"event": "content_block:start"}) == "content"


def test_classify_provider_request():
    assert classify_event({"event": "provider:request"}) == "provider"


def test_classify_session_start():
    assert classify_event({"event": "session:start"}) == "session"


def test_classify_unknown():
    assert classify_event({"event": "something:else"}) == "other"


# --- parse_timestamp ---

def test_parse_timestamp_with_offset():
    dt = parse_timestamp("2026-04-07T21:56:41.144+00:00")
    assert dt.year == 2026
    assert dt.second == 41


def test_parse_timestamp_with_z():
    dt = parse_timestamp("2026-04-07T21:56:41.144Z")
    assert dt.year == 2026


# --- compute_event_durations ---

def test_compute_durations_basic():
    """Duration = ts diff to next event."""
    events = [
        {"ts": "2026-01-01T00:00:00.000+00:00", "event": "llm:request"},
        {"ts": "2026-01-01T00:00:05.000+00:00", "event": "llm:response"},
        {"ts": "2026-01-01T00:00:06.000+00:00", "event": "tool:pre"},
    ]
    durations = compute_event_durations(events)
    assert len(durations) == 3
    assert abs(durations[0] - 5000.0) < 1  # 5 seconds in ms
    assert abs(durations[1] - 1000.0) < 1  # 1 second
    assert durations[2] == 0  # last event


def test_compute_durations_uses_llm_response_duration_ms():
    """llm:response events should use their top-level duration_ms field."""
    events = [
        {"ts": "2026-01-01T00:00:00.000+00:00", "event": "llm:request"},
        {"ts": "2026-01-01T00:00:10.000+00:00", "event": "llm:response", "duration_ms": 7500},
    ]
    durations = compute_event_durations(events)
    # llm:response should use its own duration_ms, not ts diff
    assert durations[1] == 7500


def test_compute_durations_empty():
    assert compute_event_durations([]) == []


def test_compute_durations_single_event():
    events = [{"ts": "2026-01-01T00:00:00.000+00:00", "event": "session:start"}]
    durations = compute_event_durations(events)
    assert durations == [0]


# --- pair_tool_calls ---

def test_pair_tool_calls_basic():
    """Pair tool:pre with tool:post by tool_call_id."""
    events = [
        {"ts": "2026-01-01T00:00:01.000+00:00", "event": "tool:pre",
         "data": {"tool_call_id": "tc1", "tool_name": "read_file"}},
        {"ts": "2026-01-01T00:00:01.500+00:00", "event": "tool:post",
         "data": {"tool_call_id": "tc1", "tool_name": "read_file"}},
    ]
    pairs = pair_tool_calls(events)
    assert len(pairs) == 1
    assert pairs["tc1"]["tool_name"] == "read_file"
    assert abs(pairs["tc1"]["duration_ms"] - 500.0) < 1


def test_pair_tool_calls_no_post():
    """tool:pre without matching tool:post gets duration 0."""
    events = [
        {"ts": "2026-01-01T00:00:01.000+00:00", "event": "tool:pre",
         "data": {"tool_call_id": "tc1", "tool_name": "bash"}},
    ]
    pairs = pair_tool_calls(events)
    assert pairs["tc1"]["duration_ms"] == 0


def test_pair_tool_calls_no_tool_call_id():
    """Events without tool_call_id are skipped."""
    events = [
        {"ts": "2026-01-01T00:00:01.000+00:00", "event": "tool:post",
         "data": {"raw": {}}},
    ]
    pairs = pair_tool_calls(events)
    assert len(pairs) == 0


# --- extract_delegation_info ---

def test_extract_delegation_spawned():
    event = {
        "event": "delegate:agent_spawned",
        "data": {
            "agent": "foundation:explorer",
            "sub_session_id": "0000000000000000-abc_foundation-explorer",
            "parallel_group_id": "pg_1",
        },
    }
    info = extract_delegation_info(event)
    assert info is not None
    assert info["agent"] == "foundation:explorer"
    assert info["sub_session_id"] == "0000000000000000-abc_foundation-explorer"
    assert info["parallel_group_id"] == "pg_1"
    assert info["type"] == "spawned"


def test_extract_delegation_completed():
    event = {
        "event": "delegate:agent_completed",
        "data": {
            "agent": "foundation:explorer",
            "sub_session_id": "0000000000000000-abc_foundation-explorer",
            "success": True,
        },
    }
    info = extract_delegation_info(event)
    assert info["type"] == "completed"
    assert info["success"] is True


def test_extract_delegation_failed():
    event = {
        "event": "delegate:agent_completed",
        "data": {
            "agent": "foundation:explorer",
            "sub_session_id": "0000000000000000-abc",
            "success": False,
        },
    }
    info = extract_delegation_info(event)
    assert info["success"] is False


def test_extract_delegation_non_delegation_event():
    event = {"event": "llm:request", "data": {}}
    assert extract_delegation_info(event) is None
```

**Step 2: Run tests to verify they fail**

```bash
cd modules/tool-timing-analysis && pytest tests/test_parser.py -v
```
Expected: FAIL — `parser.py` doesn't exist.

**Step 3: Implement parser.py**

Create `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/parser.py`:

```python
"""Pure functions for parsing Amplifier session events.

All functions take dicts/lists, not file paths. This makes them fully
testable with synthetic data — no filesystem required.
"""

from datetime import datetime, timezone


def classify_event(event: dict) -> str:
    """Classify an event into a category for time budgeting.

    Returns one of: llm, tool, delegation, prompt, content, provider, session, other.
    """
    event_type = event.get("event", "")
    prefix = event_type.split(":")[0] if ":" in event_type else ""

    category_map = {
        "llm": "llm",
        "tool": "tool",
        "delegate": "delegation",
        "prompt": "prompt",
        "content_block": "content",
        "provider": "provider",
        "session": "session",
        "execution": "session",
        "orchestrator": "session",
    }
    return category_map.get(prefix, "other")


def parse_timestamp(ts_str: str) -> datetime:
    """Parse an ISO 8601 timestamp string to a datetime object."""
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    return datetime.fromisoformat(ts_str)


def compute_event_durations(events: list[dict]) -> list[float]:
    """Compute duration in ms for each event.

    Duration = time until the next event (wall-clock time this event was active).
    Special case: llm:response uses its top-level duration_ms field if present.
    Last event gets duration 0.

    Returns a list of floats (ms), parallel to the input events list.
    """
    if not events:
        return []

    n = len(events)
    durations = [0.0] * n

    timestamps = []
    for e in events:
        ts_str = e.get("ts")
        if ts_str:
            timestamps.append(parse_timestamp(ts_str))
        else:
            timestamps.append(None)

    for i in range(n):
        evt = events[i]

        # llm:response has its own duration_ms (top-level field, NOT in data)
        if evt.get("event") == "llm:response" and "duration_ms" in evt:
            durations[i] = float(evt["duration_ms"])
            continue

        # Default: ts diff to next event
        if i < n - 1 and timestamps[i] is not None and timestamps[i + 1] is not None:
            diff = (timestamps[i + 1] - timestamps[i]).total_seconds() * 1000
            durations[i] = max(diff, 0)

    return durations


def pair_tool_calls(events: list[dict]) -> dict[str, dict]:
    """Pair tool:pre and tool:post events by tool_call_id.

    Returns a dict keyed by tool_call_id with:
        {"tool_name": str, "duration_ms": float, "pre_ts": str, "post_ts": str | None}

    Unpaired tool:pre events get duration_ms=0.
    """
    pre_events: dict[str, dict] = {}
    pairs: dict[str, dict] = {}

    for evt in events:
        event_type = evt.get("event", "")
        data = evt.get("data", {})
        tcid = data.get("tool_call_id")

        if not tcid:
            continue

        if event_type == "tool:pre":
            pre_events[tcid] = {
                "tool_name": data.get("tool_name", "unknown"),
                "ts": evt.get("ts"),
            }
        elif event_type == "tool:post" and tcid in pre_events:
            pre = pre_events[tcid]
            pre_ts = pre["ts"]
            post_ts = evt.get("ts")

            duration_ms = 0.0
            if pre_ts and post_ts:
                t1 = parse_timestamp(pre_ts)
                t2 = parse_timestamp(post_ts)
                duration_ms = max((t2 - t1).total_seconds() * 1000, 0)

            pairs[tcid] = {
                "tool_name": pre["tool_name"],
                "duration_ms": duration_ms,
                "pre_ts": pre_ts,
                "post_ts": post_ts,
            }

    # Add unpaired pre events with duration 0
    for tcid, pre in pre_events.items():
        if tcid not in pairs:
            pairs[tcid] = {
                "tool_name": pre["tool_name"],
                "duration_ms": 0,
                "pre_ts": pre["ts"],
                "post_ts": None,
            }

    return pairs


def extract_delegation_info(event: dict) -> dict | None:
    """Extract delegation metadata from a delegate:* event.

    Returns None for non-delegation events.
    """
    event_type = event.get("event", "")
    if not event_type.startswith("delegate:"):
        return None

    data = event.get("data", {})

    if event_type == "delegate:agent_spawned":
        return {
            "type": "spawned",
            "agent": data.get("agent", "unknown"),
            "sub_session_id": data.get("sub_session_id", ""),
            "parallel_group_id": data.get("parallel_group_id"),
            "tool_call_id": data.get("tool_call_id"),
            "success": None,
        }
    elif event_type == "delegate:agent_completed":
        return {
            "type": "completed",
            "agent": data.get("agent", "unknown"),
            "sub_session_id": data.get("sub_session_id", ""),
            "parallel_group_id": data.get("parallel_group_id"),
            "tool_call_id": data.get("tool_call_id"),
            "success": data.get("success"),
        }
    elif event_type == "delegate:error":
        return {
            "type": "error",
            "agent": data.get("agent", "unknown"),
            "sub_session_id": data.get("sub_session_id", ""),
            "parallel_group_id": data.get("parallel_group_id"),
            "tool_call_id": data.get("tool_call_id"),
            "success": False,
        }

    return None
```

**Step 4: Run tests to verify they pass**

```bash
cd modules/tool-timing-analysis && pytest tests/test_parser.py -v
```
Expected: All tests PASS.

**Step 5: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "feat: add parser.py with event classification, duration computation, tool pairing"
```

---

### Task 3: parser.py — Turn Detection

**Files:**
- Modify: `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/parser.py`
- Modify: `modules/tool-timing-analysis/tests/test_parser.py`

**Step 1: Write the failing tests**

Append to `tests/test_parser.py`:

```python
from amplifier_module_tool_timing_analysis.parser import detect_turns


# --- detect_turns ---

def test_detect_turns_single_turn():
    """Single turn with prompt:submit and prompt:complete bookends."""
    events = [
        {"ts": "2026-01-01T00:00:00+00:00", "event": "session:start", "data": {}},
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "Hello world"}},
        {"ts": "2026-01-01T00:00:02+00:00", "event": "llm:request", "data": {}},
        {"ts": "2026-01-01T00:00:07+00:00", "event": "llm:response",
         "duration_ms": 4500, "data": {"usage": {"input": 100, "output": 50}}},
        {"ts": "2026-01-01T00:00:08+00:00", "event": "prompt:complete",
         "data": {"prompt": "Hello world"}},
    ]
    turns = detect_turns(events)
    assert len(turns) == 1
    assert turns[0]["prompt"] == "Hello world"
    assert turns[0]["start_index"] == 1
    assert turns[0]["end_index"] == 4
    assert turns[0]["is_active"] is False


def test_detect_turns_multiple():
    """Two complete turns."""
    events = [
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "First"}},
        {"ts": "2026-01-01T00:00:05+00:00", "event": "prompt:complete",
         "data": {}},
        {"ts": "2026-01-01T00:00:10+00:00", "event": "prompt:submit",
         "data": {"prompt": "Second"}},
        {"ts": "2026-01-01T00:00:15+00:00", "event": "prompt:complete",
         "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns) == 2
    assert turns[0]["prompt"] == "First"
    assert turns[1]["prompt"] == "Second"


def test_detect_turns_active_turn_no_complete():
    """Turn without prompt:complete is marked as active."""
    events = [
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "In progress"}},
        {"ts": "2026-01-01T00:00:05+00:00", "event": "llm:request", "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns) == 1
    assert turns[0]["is_active"] is True


def test_detect_turns_preamble_events():
    """Events before first prompt:submit are preamble (no turn)."""
    events = [
        {"ts": "2026-01-01T00:00:00+00:00", "event": "session:start", "data": {}},
        {"ts": "2026-01-01T00:00:00.100+00:00", "event": "session:start", "data": {}},
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "Hello"}},
        {"ts": "2026-01-01T00:00:05+00:00", "event": "prompt:complete", "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns) == 1
    assert turns[0]["preamble_count"] == 2


def test_detect_turns_no_prompt_submit():
    """Session with no prompt:submit gets a synthetic turn."""
    events = [
        {"ts": "2026-01-01T00:00:00+00:00", "event": "session:start", "data": {}},
        {"ts": "2026-01-01T00:00:02+00:00", "event": "llm:request", "data": {}},
        {"ts": "2026-01-01T00:00:07+00:00", "event": "llm:response", "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns) == 1
    assert turns[0]["prompt"] == "(no prompt — background/automated session)"


def test_detect_turns_empty():
    turns = detect_turns([])
    assert turns == []


def test_detect_turns_prompt_truncated():
    """Long prompts are truncated to 100 chars."""
    events = [
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "A" * 200}},
        {"ts": "2026-01-01T00:00:05+00:00", "event": "prompt:complete", "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns[0]["prompt"]) <= 103  # 100 + "..."
```

**Step 2: Run tests to verify they fail**

```bash
cd modules/tool-timing-analysis && pytest tests/test_parser.py::test_detect_turns_single_turn -v
```
Expected: FAIL — `detect_turns` not importable.

**Step 3: Add detect_turns to parser.py**

Add the following function to `parser.py`:

```python
def detect_turns(events: list[dict]) -> list[dict]:
    """Detect turn boundaries using prompt:submit / prompt:complete bookends.

    Returns list of turn dicts with:
        index, prompt, start_index, end_index, ts_start, ts_end,
        is_active, preamble_count, events (sub-list of events in this turn)
    """
    if not events:
        return []

    turns = []
    current_turn = None
    preamble_count = 0
    has_any_prompt_submit = any(e.get("event") == "prompt:submit" for e in events)

    # If no prompt:submit at all, wrap everything in a synthetic turn
    if not has_any_prompt_submit:
        return [{
            "index": 0,
            "prompt": "(no prompt — background/automated session)",
            "start_index": 0,
            "end_index": len(events) - 1,
            "ts_start": events[0].get("ts"),
            "ts_end": events[-1].get("ts"),
            "is_active": False,
            "preamble_count": 0,
            "events": events,
        }]

    for i, evt in enumerate(events):
        event_type = evt.get("event", "")

        if event_type == "prompt:submit":
            # Close previous turn if still open
            if current_turn is not None:
                current_turn["end_index"] = i - 1
                current_turn["ts_end"] = events[i - 1].get("ts")
                current_turn["is_active"] = True  # no prompt:complete found
                turns.append(current_turn)

            # Start new turn
            prompt_text = evt.get("data", {}).get("prompt", "")
            if len(prompt_text) > 100:
                prompt_text = prompt_text[:100] + "..."

            current_turn = {
                "index": len(turns),
                "prompt": prompt_text,
                "start_index": i,
                "end_index": None,
                "ts_start": evt.get("ts"),
                "ts_end": None,
                "is_active": True,
                "preamble_count": preamble_count if len(turns) == 0 else 0,
                "events": [],
            }

        elif event_type == "prompt:complete" and current_turn is not None:
            current_turn["end_index"] = i
            current_turn["ts_end"] = evt.get("ts")
            current_turn["is_active"] = False
            current_turn["events"] = events[current_turn["start_index"]:i + 1]
            turns.append(current_turn)
            current_turn = None

        elif current_turn is None:
            # Events before first prompt:submit
            preamble_count += 1

    # Handle unclosed last turn
    if current_turn is not None:
        current_turn["end_index"] = len(events) - 1
        current_turn["ts_end"] = events[-1].get("ts")
        current_turn["is_active"] = True
        current_turn["events"] = events[current_turn["start_index"]:]
        turns.append(current_turn)

    return turns
```

**Step 4: Run tests to verify they pass**

```bash
cd modules/tool-timing-analysis && pytest tests/test_parser.py -v
```
Expected: All tests PASS (both old and new).

**Step 5: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "feat: add turn detection to parser.py"
```

---

### Task 4: resolver.py — Filesystem I/O

**Files:**
- Create: `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/resolver.py`
- Test: `modules/tool-timing-analysis/tests/test_resolver.py`

**Step 1: Write the failing tests**

Create `modules/tool-timing-analysis/tests/test_resolver.py`:

```python
"""Tests for resolver.py — filesystem integration tests using tmp_path."""

import json

import pytest
from amplifier_module_tool_timing_analysis.resolver import (
    read_session_events,
    read_session_metadata,
    resolve_and_read,
    resolve_session_path,
)


@pytest.fixture
def fake_project(tmp_path):
    """Create a fake project with one session."""
    project_dir = tmp_path / "projects" / "-Users-test-repos-myproject"
    session_dir = project_dir / "sessions" / "abc-123"
    session_dir.mkdir(parents=True)

    events = [
        {"ts": "2026-01-01T00:00:00+00:00", "event": "session:start", "data": {}},
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "Hello"}},
        {"ts": "2026-01-01T00:00:05+00:00", "event": "llm:response",
         "duration_ms": 3000, "data": {"usage": {"input": 100, "output": 50}}},
        {"ts": "2026-01-01T00:00:06+00:00", "event": "prompt:complete", "data": {}},
    ]
    events_file = session_dir / "events.jsonl"
    with open(events_file, "w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")

    metadata = {
        "session_id": "abc-123",
        "name": "Test Session",
        "created": "2026-01-01T00:00:00+00:00",
    }
    with open(session_dir / "metadata.json", "w") as f:
        json.dump(metadata, f)

    return tmp_path, project_dir, session_dir


def test_resolve_session_path(fake_project):
    tmp_path, project_dir, session_dir = fake_project
    path = resolve_session_path(
        session_id="abc-123",
        project_slug="-Users-test-repos-myproject",
        projects_dir=tmp_path / "projects",
    )
    assert path == session_dir


def test_resolve_session_path_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        resolve_session_path(
            session_id="nonexistent",
            project_slug="-Users-test",
            projects_dir=tmp_path / "projects",
        )


def test_read_session_events(fake_project):
    _, _, session_dir = fake_project
    events = read_session_events(session_dir)
    assert len(events) == 4
    assert events[0]["event"] == "session:start"
    assert events[2]["duration_ms"] == 3000  # top-level field preserved


def test_read_session_events_empty(tmp_path):
    session_dir = tmp_path / "empty_session"
    session_dir.mkdir()
    (session_dir / "events.jsonl").write_text("")
    events = read_session_events(session_dir)
    assert events == []


def test_read_session_events_missing_file(tmp_path):
    session_dir = tmp_path / "no_events"
    session_dir.mkdir()
    events = read_session_events(session_dir)
    assert events == []


def test_read_session_events_skips_malformed_lines(tmp_path):
    session_dir = tmp_path / "bad_session"
    session_dir.mkdir()
    events_file = session_dir / "events.jsonl"
    events_file.write_text('{"event": "ok"}\nnot json\n{"event": "also_ok"}\n')
    events = read_session_events(session_dir)
    assert len(events) == 2


def test_read_session_metadata(fake_project):
    _, _, session_dir = fake_project
    meta = read_session_metadata(session_dir)
    assert meta["name"] == "Test Session"
    assert meta["session_id"] == "abc-123"


def test_read_session_metadata_missing(tmp_path):
    session_dir = tmp_path / "no_meta"
    session_dir.mkdir()
    meta = read_session_metadata(session_dir)
    assert meta == {}


def test_resolve_and_read_by_path(fake_project):
    _, _, session_dir = fake_project
    path, events, metadata = resolve_and_read(path=str(session_dir))
    assert path == session_dir
    assert len(events) == 4
    assert metadata["name"] == "Test Session"


def test_resolve_and_read_by_session_id(fake_project):
    tmp_path, _, session_dir = fake_project
    path, events, metadata = resolve_and_read(
        session_id="abc-123",
        project_slug="-Users-test-repos-myproject",
        projects_dir=tmp_path / "projects",
    )
    assert path == session_dir
    assert len(events) == 4


def test_resolve_and_read_path_not_found():
    with pytest.raises(FileNotFoundError):
        resolve_and_read(path="/nonexistent/path")
```

**Step 2: Run tests to verify they fail**

```bash
cd modules/tool-timing-analysis && pytest tests/test_resolver.py -v
```
Expected: FAIL — `resolver.py` doesn't exist.

**Step 3: Implement resolver.py**

Create `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/resolver.py`:

```python
"""Filesystem I/O for reading session data.

Thin wrapper around file operations. All parsing logic lives in parser.py.
"""

import json
from pathlib import Path


def resolve_session_path(
    session_id: str,
    project_slug: str,
    projects_dir: Path | None = None,
) -> Path:
    """Resolve a session ID + project slug to a session directory path.

    Args:
        session_id: The session UUID or child session ID.
        project_slug: The project directory name (slug).
        projects_dir: Base projects directory. Defaults to ~/.amplifier/projects/.

    Returns:
        Path to the session directory.

    Raises:
        FileNotFoundError: If the session directory doesn't exist.
    """
    if projects_dir is None:
        projects_dir = Path.home() / ".amplifier" / "projects"

    session_dir = projects_dir / project_slug / "sessions" / session_id

    if not session_dir.exists():
        raise FileNotFoundError(f"Session not found: {session_dir}")

    return session_dir


def read_session_events(session_dir: Path) -> list[dict]:
    """Read all events from a session's events.jsonl.

    Skips malformed JSON lines. Returns empty list if file missing or empty.
    """
    events_file = session_dir / "events.jsonl"

    if not events_file.exists():
        return []

    events = []
    with open(events_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    return events


def read_session_metadata(session_dir: Path) -> dict:
    """Read metadata.json for a session. Returns empty dict if missing."""
    meta_file = session_dir / "metadata.json"

    if not meta_file.exists():
        return {}

    try:
        with open(meta_file, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def resolve_and_read(
    path: str | None = None,
    session_id: str | None = None,
    project_slug: str | None = None,
    projects_dir: Path | None = None,
) -> tuple[Path, list[dict], dict]:
    """Resolve session path and read events + metadata.

    Args:
        path: Direct path to session directory (preferred).
        session_id: Session ID (requires project_slug).
        project_slug: Project slug (required with session_id).
        projects_dir: Override for projects base directory.

    Returns:
        Tuple of (session_path, events, metadata).

    Raises:
        FileNotFoundError: If session directory doesn't exist.
    """
    if path:
        session_dir = Path(path)
        if not session_dir.exists():
            raise FileNotFoundError(f"Session not found at path: {path}")
    else:
        session_dir = resolve_session_path(
            session_id=session_id,
            project_slug=project_slug,
            projects_dir=projects_dir,
        )

    events = read_session_events(session_dir)
    metadata = read_session_metadata(session_dir)

    return session_dir, events, metadata
```

**Step 4: Run tests to verify they pass**

```bash
cd modules/tool-timing-analysis && pytest tests/test_resolver.py -v
```
Expected: All tests PASS.

**Step 5: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "feat: add resolver.py for session path resolution and event reading"
```

---

### Task 5: analyzer.py — Core Session Analysis (Single-Turn, No Children)

**Files:**
- Create: `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/analyzer.py`
- Test: `modules/tool-timing-analysis/tests/test_analyzer.py`

**Step 1: Write the failing tests**

Create `modules/tool-timing-analysis/tests/test_analyzer.py`:

```python
"""Tests for analyzer.py — core logic with synthetic events."""

from amplifier_module_tool_timing_analysis.analyzer import analyze_session


def _make_events(specs):
    """Helper: make a list of event dicts from compact specs.

    Each spec is (ts_offset_s, event_type, data_dict, extra_top_level_dict).
    ts_offset_s is seconds from start of a fixed base time.
    """
    events = []
    for spec in specs:
        ts_offset, event_type = spec[0], spec[1]
        data = spec[2] if len(spec) > 2 else {}
        extra = spec[3] if len(spec) > 3 else {}

        minutes = int(ts_offset) // 60
        seconds = ts_offset - (minutes * 60)
        ts = f"2026-01-01T00:{minutes:02d}:{seconds:06.3f}+00:00"

        evt = {
            "ts": ts,
            "event": event_type,
            "data": data,
            "session_id": "test-session",
            "lvl": "INFO",
            **extra,
        }
        events.append(evt)
    return events


def test_analyze_single_turn_basic():
    """Basic single-turn session with one LLM call."""
    events = _make_events([
        (0, "session:start"),
        (1, "prompt:submit", {"prompt": "Hello world"}),
        (2, "llm:request", {"provider": "anthropic", "model": "claude-opus-4-6"}),
        (7, "llm:response", {"usage": {"input": 100, "output": 50}, "provider": "anthropic"},
         {"duration_ms": 4500}),
        (8, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={"name": "Test"})

    assert result["session_id"] == "test-session"
    assert result["name"] == "Test"
    assert result["summary"]["turn_count"] == 1
    assert result["summary"]["llm_calls"] == 1
    assert len(result["turns"]) == 1

    turn = result["turns"][0]
    assert turn["prompt"] == "Hello world"
    assert len(turn["llm_calls"]) == 1
    assert turn["llm_calls"][0]["duration_s"] == 4.5


def test_analyze_multi_turn():
    """Two-turn session."""
    events = _make_events([
        (0, "session:start"),
        (1, "prompt:submit", {"prompt": "Turn 1"}),
        (2, "llm:request", {"provider": "anthropic"}),
        (5, "llm:response", {"usage": {"input": 50, "output": 25}},
         {"duration_ms": 2500}),
        (6, "prompt:complete", {}),
        (60, "prompt:submit", {"prompt": "Turn 2"}),
        (61, "llm:request", {"provider": "anthropic"}),
        (70, "llm:response", {"usage": {"input": 80, "output": 40}},
         {"duration_ms": 8000}),
        (71, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={})

    assert result["summary"]["turn_count"] == 2
    assert result["summary"]["llm_calls"] == 2
    assert len(result["turns"]) == 2
    assert result["turns"][0]["prompt"] == "Turn 1"
    assert result["turns"][1]["prompt"] == "Turn 2"


def test_analyze_with_tool_calls():
    """Session with tool calls — verifies tool_calls_summary."""
    events = _make_events([
        (1, "prompt:submit", {"prompt": "Read some files"}),
        (2, "tool:pre", {"tool_call_id": "tc1", "tool_name": "read_file"}),
        (2.5, "tool:post", {"tool_call_id": "tc1", "tool_name": "read_file"}),
        (3, "tool:pre", {"tool_call_id": "tc2", "tool_name": "read_file"}),
        (3.3, "tool:post", {"tool_call_id": "tc2", "tool_name": "read_file"}),
        (4, "tool:pre", {"tool_call_id": "tc3", "tool_name": "grep"}),
        (5, "tool:post", {"tool_call_id": "tc3", "tool_name": "grep"}),
        (6, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={})
    turn = result["turns"][0]

    assert turn["tool_calls_summary"]["count"] == 3
    by_tool = {t["tool"]: t for t in turn["tool_calls_summary"]["by_tool"]}
    assert by_tool["read_file"]["count"] == 2
    assert by_tool["grep"]["count"] == 1


def test_analyze_time_budget():
    """Time budget percentages should sum to approximately 100%."""
    events = _make_events([
        (1, "prompt:submit", {"prompt": "Test"}),
        (2, "llm:request", {"provider": "anthropic"}),
        (7, "llm:response", {"usage": {"input": 100, "output": 50}},
         {"duration_ms": 4500}),
        (8, "tool:pre", {"tool_call_id": "tc1", "tool_name": "bash"}),
        (10, "tool:post", {"tool_call_id": "tc1", "tool_name": "bash"}),
        (11, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={})
    budget = result["time_budget"]

    total_pct = budget["llm_pct"] + budget["tools_pct"] + budget["delegation_pct"] + budget["overhead_pct"]
    assert 95 <= total_pct <= 105


def test_analyze_idle_time_detection():
    """Idle time between turns should be detected."""
    events = _make_events([
        (1, "prompt:submit", {"prompt": "First"}),
        (5, "prompt:complete", {}),
        (305, "prompt:submit", {"prompt": "Second"}),
        (310, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={})
    timing = result["timing"]

    assert timing["idle_s"] > 200
    assert "idle_note" in timing


def test_analyze_empty_events():
    """Empty events list produces minimal result."""
    result = analyze_session([], metadata={})
    assert result["summary"]["turn_count"] == 0
    assert result["summary"]["total_events"] == 0
    assert result["turns"] == []


def test_analyze_bottlenecks_ranked():
    """Bottlenecks should be ranked by duration, descending."""
    events = _make_events([
        (1, "prompt:submit", {"prompt": "Test"}),
        (2, "llm:request", {"provider": "anthropic"}),
        (4, "llm:response", {"usage": {"input": 50, "output": 25}},
         {"duration_ms": 1500}),
        (5, "llm:request", {"provider": "anthropic"}),
        (15, "llm:response", {"usage": {"input": 100, "output": 50}},
         {"duration_ms": 9000}),
        (16, "tool:pre", {"tool_call_id": "tc1", "tool_name": "bash"}),
        (21, "tool:post", {"tool_call_id": "tc1", "tool_name": "bash"}),
        (22, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={})
    bottlenecks = result["bottlenecks"]

    assert len(bottlenecks) >= 2
    assert bottlenecks[0]["duration_s"] >= bottlenecks[1]["duration_s"]
    assert bottlenecks[0]["duration_s"] == 9.0


def test_analyze_session_id_from_events():
    """session_id should come from events if not in metadata."""
    events = _make_events([
        (0, "session:start"),
    ])
    result = analyze_session(events, metadata={})
    assert result["session_id"] == "test-session"


def test_analyze_token_counts():
    """Token usage should be summed from all llm:response events."""
    events = _make_events([
        (1, "prompt:submit", {"prompt": "Test"}),
        (2, "llm:request", {}),
        (5, "llm:response", {"usage": {"input": 100, "output": 50}},
         {"duration_ms": 2000}),
        (6, "llm:request", {}),
        (10, "llm:response", {"usage": {"input": 200, "output": 80}},
         {"duration_ms": 3000}),
        (11, "prompt:complete", {}),
    ])

    result = analyze_session(events, metadata={})
    assert result["summary"]["total_input_tokens"] == 300
    assert result["summary"]["total_output_tokens"] == 130
```

**Step 2: Run tests to verify they fail**

```bash
cd modules/tool-timing-analysis && pytest tests/test_analyzer.py -v
```
Expected: FAIL — `analyzer.py` doesn't exist.

**Step 3: Implement analyzer.py**

Create `modules/tool-timing-analysis/amplifier_module_tool_timing_analysis/analyzer.py`. This is the largest file — the core analysis engine. It takes events, detects turns, computes durations, pairs tool calls, summarizes LLM calls, handles delegations, computes time budgets, ranks bottlenecks, and returns the fully pre-computed result dict.

The implementation must:
1. Import all parser functions: `classify_event`, `compute_event_durations`, `detect_turns`, `extract_delegation_info`, `pair_tool_calls`, `parse_timestamp`
2. Expose `analyze_session(events, metadata, session_path, child_resolver, max_depth, _current_depth)` as the main entry point
3. Have private helpers: `_analyze_turn()`, `_compute_timing()`, `_compute_time_budget()`, `_build_tool_summary()`, `_empty_result()`
4. LLM call processing: iterate `llm:request` events, look ahead for matching `llm:response`, use `event["duration_ms"]` (top-level), extract `data.usage` tokens
5. Tool call processing: use `pair_tool_calls()` results, filter to turn-scope by `tool_call_id` match
6. Delegation processing: pair `delegate:agent_spawned` with `delegate:agent_completed` by `sub_session_id`, compute duration from timestamp diff
7. Bottleneck collection: gather from all LLM calls, long tool calls (>1s), and delegation durations; sort descending; cap at 10
8. Return the full output schema as documented in the design spec

**Step 4: Run tests to verify they pass**

```bash
cd modules/tool-timing-analysis && pytest tests/test_analyzer.py -v
```
Expected: All tests PASS.

**Step 5: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "feat: add analyzer.py with session timing analysis engine"
```

---

### Task 6: analyzer.py — Recursive Child Session Analysis

**Files:**
- Modify: `modules/tool-timing-analysis/tests/test_analyzer.py`

**Step 1: Write the tests for child session recursion**

Append to `tests/test_analyzer.py`:

```python
def test_analyze_with_delegation_and_child_resolver():
    """Delegation with child resolver resolves child session."""
    parent_events = _make_events([
        (1, "prompt:submit", {"prompt": "Delegate something"}),
        (2, "delegate:agent_spawned", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-abc",
        }),
        (30, "delegate:agent_completed", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-abc",
            "success": True,
        }),
        (31, "prompt:complete", {}),
    ])

    child_events = _make_events([
        (0, "session:start"),
        (1, "prompt:submit", {"prompt": "Child task"}),
        (2, "llm:request", {"provider": "anthropic"}),
        (5, "llm:response", {"usage": {"input": 100, "output": 50}},
         {"duration_ms": 2500}),
        (6, "prompt:complete", {}),
    ])
    for e in child_events:
        e["session_id"] = "child-abc"

    def child_resolver(sub_session_id):
        if sub_session_id == "child-abc":
            return child_events
        return None

    result = analyze_session(
        parent_events, metadata={}, child_resolver=child_resolver, max_depth=3
    )

    turn = result["turns"][0]
    assert len(turn["delegations"]) == 1

    deleg = turn["delegations"][0]
    assert deleg["agent"] == "foundation:explorer"
    assert deleg["success"] is True
    assert "summary" in deleg
    assert deleg["summary"]["llm_calls"] == 1


def test_analyze_depth_limit_hit():
    """Depth limit prevents recursion beyond max_depth."""
    parent_events = _make_events([
        (1, "prompt:submit", {"prompt": "Root task"}),
        (2, "delegate:agent_spawned", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-abc",
        }),
        (30, "delegate:agent_completed", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-abc",
            "success": True,
        }),
        (31, "prompt:complete", {}),
    ])

    child_events = _make_events([
        (1, "prompt:submit", {"prompt": "Child task"}),
        (2, "llm:request", {}),
        (5, "llm:response", {"usage": {"input": 50, "output": 25}},
         {"duration_ms": 2000}),
        (6, "prompt:complete", {}),
    ])

    def child_resolver(sub_session_id):
        return child_events

    result = analyze_session(
        parent_events, metadata={}, child_resolver=child_resolver, max_depth=1
    )

    assert result["depth_limit_hit"] is True
    deleg = result["turns"][0]["delegations"][0]
    assert deleg.get("depth_limited") is True
    assert "summary" not in deleg


def test_analyze_missing_child_session():
    """Child resolver returns None — child session not found."""
    parent_events = _make_events([
        (1, "prompt:submit", {"prompt": "Root task"}),
        (2, "delegate:agent_spawned", {
            "agent": "foundation:explorer",
            "sub_session_id": "missing-child",
        }),
        (30, "delegate:agent_completed", {
            "agent": "foundation:explorer",
            "sub_session_id": "missing-child",
            "success": True,
        }),
        (31, "prompt:complete", {}),
    ])

    def child_resolver(sub_session_id):
        return None

    result = analyze_session(
        parent_events, metadata={}, child_resolver=child_resolver, max_depth=3
    )

    deleg = result["turns"][0]["delegations"][0]
    assert deleg.get("error") == "child session not found"


def test_analyze_no_child_resolver():
    """Without child_resolver, delegations don't recurse."""
    parent_events = _make_events([
        (1, "prompt:submit", {"prompt": "Root task"}),
        (2, "delegate:agent_spawned", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-abc",
        }),
        (30, "delegate:agent_completed", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-abc",
            "success": True,
        }),
        (31, "prompt:complete", {}),
    ])

    result = analyze_session(parent_events, metadata={}, child_resolver=None)

    deleg = result["turns"][0]["delegations"][0]
    assert "summary" not in deleg
    assert deleg["agent"] == "foundation:explorer"


def test_analyze_tree_counts_include_children():
    """tree_events and tree_agents should include child sessions."""
    parent_events = _make_events([
        (1, "prompt:submit", {"prompt": "Root"}),
        (2, "delegate:agent_spawned", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-1",
        }),
        (30, "delegate:agent_completed", {
            "agent": "foundation:explorer",
            "sub_session_id": "child-1",
            "success": True,
        }),
        (31, "prompt:complete", {}),
    ])

    child_events = _make_events([
        (1, "prompt:submit", {"prompt": "Child"}),
        (5, "prompt:complete", {}),
    ])

    def child_resolver(sub_session_id):
        return child_events if sub_session_id == "child-1" else None

    result = analyze_session(
        parent_events, metadata={}, child_resolver=child_resolver, max_depth=3
    )

    assert result["summary"]["tree_events"] > result["summary"]["total_events"]
    assert result["summary"]["tree_agents"] >= 1
```

**Step 2: Run tests**

```bash
cd modules/tool-timing-analysis && pytest tests/test_analyzer.py -v
```
Expected: All tests PASS (if Task 5 analyzer.py includes recursion support). If any fail, fix the specific issue in `analyzer.py`.

**Step 3: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "test: add recursive child session analysis tests"
```

---

### Task 7: Integration Test with Real Session Data

**Files:**
- Create: `modules/tool-timing-analysis/tests/test_integration.py`

This task validates the module against real session data from `~/.amplifier/projects/`.

**Step 1: Write the integration test**

Create `modules/tool-timing-analysis/tests/test_integration.py`:

```python
"""Integration test — runs analyzer against real session data.

Skipped if the test session doesn't exist on disk (CI environments).
"""

import json
from pathlib import Path

import pytest

# The session from the design spec with 11,218 events across 30 sessions
REAL_SESSION_DIR = Path.home() / ".amplifier" / "projects" / (
    "-Users-mpaidiparthy-repos-amplifier-grove-canvas_worktrees-session_35"
) / "sessions" / "e6c83ce4-3f10-45fa-a6d3-652bd72761a8"

requires_real_data = pytest.mark.skipif(
    not REAL_SESSION_DIR.exists(),
    reason="Real session data not available",
)


@requires_real_data
def test_analyze_real_session_depth_1():
    """Analyze real session at depth 1 (no child recursion)."""
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    assert len(events) > 200

    result = analyze_session(events, metadata=metadata, max_depth=1)

    assert result["session_id"] == "e6c83ce4-3f10-45fa-a6d3-652bd72761a8"
    assert result["name"] == "Reviewing Workspace Redesign Plan"
    assert result["summary"]["turn_count"] > 0
    assert result["summary"]["llm_calls"] > 0
    assert result["timing"]["wall_clock_s"] > 0
    assert len(result["turns"]) > 0
    assert len(result["bottlenecks"]) > 0

    # Verify bottlenecks sorted descending
    for i in range(len(result["bottlenecks"]) - 1):
        assert result["bottlenecks"][i]["duration_s"] >= result["bottlenecks"][i + 1]["duration_s"]


@requires_real_data
def test_analyze_real_session_depth_3_with_children():
    """Analyze real session at depth 3 — resolves child sessions."""
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    def child_resolver(sub_session_id):
        child_dir = REAL_SESSION_DIR.parent / sub_session_id
        if child_dir.exists():
            return read_session_events(child_dir)
        return None

    result = analyze_session(
        events, metadata=metadata,
        session_path=str(REAL_SESSION_DIR),
        child_resolver=child_resolver,
        max_depth=3,
    )

    assert result["summary"]["tree_events"] > result["summary"]["total_events"]
    assert result["summary"]["tree_agents"] > 0

    has_resolved = False
    for turn in result["turns"]:
        for deleg in turn.get("delegations", []):
            if "summary" in deleg:
                has_resolved = True
                assert deleg["summary"]["total_events"] > 0
                break
    assert has_resolved, "At least one delegation should have been resolved"


@requires_real_data
def test_analyze_real_session_output_size():
    """Output should be within LLM context budget (< 50KB JSON)."""
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    def child_resolver(sub_session_id):
        child_dir = REAL_SESSION_DIR.parent / sub_session_id
        if child_dir.exists():
            return read_session_events(child_dir)
        return None

    result = analyze_session(
        events, metadata=metadata,
        child_resolver=child_resolver,
        max_depth=3,
    )

    output_json = json.dumps(result)
    output_kb = len(output_json) / 1024

    assert output_kb < 50, f"Output is {output_kb:.1f}KB — too large for LLM context"
```

**Step 2: Run the integration tests**

```bash
cd modules/tool-timing-analysis && pytest tests/test_integration.py -v --timeout=60
```
Expected: PASS if real session data exists (will skip in CI).

**Step 3: Fix any issues discovered by real data**

If any test fails, debug and fix the specific issue in `parser.py` or `analyzer.py`. Common issues from real data:
- Missing `ts` fields on some events (handle gracefully)
- `content_block` prefix has underscore not colon (already handled in `classify_event`)
- `delegate:error` events without `sub_session_id`
- `tool:post` events without `tool_call_id` (the internal ones with just `raw`)

**Step 4: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "test: add integration tests against real session data"
```

---

### Task 8: End-to-End Mount + Execute Test

**Files:**
- Modify: `modules/tool-timing-analysis/tests/test_mount.py`

**Step 1: Write end-to-end test**

Append to `tests/test_mount.py`:

```python
import json
import tempfile
from pathlib import Path


@pytest.mark.asyncio
async def test_tool_execute_with_path(tmp_path):
    """Full end-to-end: mount tool, create session data, execute."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()
    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]

    # Create a fake session
    session_dir = tmp_path / "test-session"
    session_dir.mkdir()

    events = [
        {"ts": "2026-01-01T00:00:00+00:00", "event": "session:start",
         "data": {}, "session_id": "s1", "lvl": "INFO"},
        {"ts": "2026-01-01T00:00:01+00:00", "event": "prompt:submit",
         "data": {"prompt": "Hello"}, "session_id": "s1", "lvl": "INFO"},
        {"ts": "2026-01-01T00:00:05+00:00", "event": "llm:response",
         "data": {"usage": {"input": 100, "output": 50}},
         "duration_ms": 3500, "session_id": "s1", "lvl": "INFO"},
        {"ts": "2026-01-01T00:00:06+00:00", "event": "prompt:complete",
         "data": {}, "session_id": "s1", "lvl": "INFO"},
    ]
    with open(session_dir / "events.jsonl", "w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    with open(session_dir / "metadata.json", "w") as f:
        json.dump({"session_id": "s1", "name": "E2E Test"}, f)

    result = await tool.execute({"path": str(session_dir)})

    assert result.success is True
    assert isinstance(result.output, dict)
    assert result.output["name"] == "E2E Test"
    assert result.output["summary"]["turn_count"] == 1


@pytest.mark.asyncio
async def test_tool_execute_session_not_found():
    """Execute with nonexistent path returns error."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()
    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]
    result = await tool.execute({"path": "/nonexistent/session"})

    assert result.success is False
    assert "not found" in result.output.lower()


@pytest.mark.asyncio
async def test_tool_execute_requires_project_slug_with_session_id():
    """session_id without project_slug returns error."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()
    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]
    result = await tool.execute({"session_id": "abc-123"})

    assert result.success is False
    assert "project_slug" in result.output.lower()


@pytest.mark.asyncio
async def test_tool_execute_max_depth_clamped(tmp_path):
    """max_depth > 4 should be clamped to 4."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()
    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]

    session_dir = tmp_path / "clamped"
    session_dir.mkdir()
    (session_dir / "events.jsonl").write_text("")
    (session_dir / "metadata.json").write_text('{"session_id": "x"}')

    result = await tool.execute({"path": str(session_dir), "max_depth": 10})

    assert result.success is True
```

**Step 2: Run all tests**

```bash
cd modules/tool-timing-analysis && pytest tests/ -v
```
Expected: All tests PASS.

**Step 3: Commit**

```bash
cd modules/tool-timing-analysis && git add -A && git commit -m "test: add end-to-end mount + execute tests"
```

---

### Task 9: Final Verification + Smoke Test

**Files:**
- None created — verification only

**Step 1: Run the full test suite**

```bash
cd modules/tool-timing-analysis && pytest tests/ -v --tb=short
```
Expected: All tests PASS.

**Step 2: Run code quality checks**

```bash
cd modules/tool-timing-analysis && python -m ruff check . && python -m ruff format --check .
```
Fix any issues found.

**Step 3: Verify the module installs cleanly**

```bash
cd modules/tool-timing-analysis && pip install -e . && python -c "from amplifier_module_tool_timing_analysis import mount; print('Import OK')"
```

**Step 4: Run the real session analysis as a smoke test**

```bash
cd modules/tool-timing-analysis && python3 -c "
from amplifier_module_tool_timing_analysis.resolver import resolve_and_read
from amplifier_module_tool_timing_analysis.analyzer import analyze_session
import json

path, events, metadata = resolve_and_read(
    session_id='e6c83ce4-3f10-45fa-a6d3-652bd72761a8',
    project_slug='-Users-mpaidiparthy-repos-amplifier-grove-canvas_worktrees-session_35',
)

def child_resolver(sub_session_id):
    from amplifier_module_tool_timing_analysis.resolver import read_session_events
    child_dir = path.parent / sub_session_id
    if child_dir.exists():
        return read_session_events(child_dir)
    return None

result = analyze_session(events, metadata=metadata, session_path=str(path), child_resolver=child_resolver, max_depth=3)
print(f'Session: {result[\"name\"]}')
print(f'Turns: {result[\"summary\"][\"turn_count\"]}')
print(f'Tree events: {result[\"summary\"][\"tree_events\"]}')
print(f'Tree agents: {result[\"summary\"][\"tree_agents\"]}')
print(f'Output size: {len(json.dumps(result)) / 1024:.1f} KB')
print(f'Top bottleneck: {result[\"bottlenecks\"][0][\"description\"]} ({result[\"bottlenecks\"][0][\"duration_s\"]}s)')
"
```
Expected: Prints session summary with ~39 turns, 11,000+ tree events, 29+ agents, output under 50KB.

**Step 5: Final commit**

```bash
cd /Users/mpaidiparthy/repos/amplifier-session-browser && git add modules/ && git commit -m "feat: complete timing-analysis module v1"
```

---

## Known Gaps (post-v1 follow-up)

1. **Log viewer API integration** — expose this module's output via `GET /api/session/<id>/timing` in the Flask app.
2. **Cross-session comparison** — `timing_analysis(operation="compare", session_ids=[...])` — explicitly deferred.
3. **Token cost estimation** — requires pricing data that changes; out of scope.
4. **Output truncation for very deep trees** — if max_depth=4 hits sessions with hundreds of children, output may exceed 50KB. May need per-child summary truncation.
5. **Streaming analysis for very large sessions** — 281MB events.jsonl loads ~2GB into memory as parsed dicts. May need streaming parser for extreme cases.
