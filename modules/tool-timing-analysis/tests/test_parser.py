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
        {
            "ts": "2026-01-01T00:00:10.000+00:00",
            "event": "llm:response",
            "duration_ms": 7500,
        },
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
        {
            "ts": "2026-01-01T00:00:01.000+00:00",
            "event": "tool:pre",
            "data": {"tool_call_id": "tc1", "tool_name": "read_file"},
        },
        {
            "ts": "2026-01-01T00:00:01.500+00:00",
            "event": "tool:post",
            "data": {"tool_call_id": "tc1", "tool_name": "read_file"},
        },
    ]
    pairs = pair_tool_calls(events)
    assert len(pairs) == 1
    assert pairs["tc1"]["tool_name"] == "read_file"
    assert abs(pairs["tc1"]["duration_ms"] - 500.0) < 1


def test_pair_tool_calls_no_post():
    """tool:pre without matching tool:post gets duration 0."""
    events = [
        {
            "ts": "2026-01-01T00:00:01.000+00:00",
            "event": "tool:pre",
            "data": {"tool_call_id": "tc1", "tool_name": "bash"},
        },
    ]
    pairs = pair_tool_calls(events)
    assert pairs["tc1"]["duration_ms"] == 0


def test_pair_tool_calls_no_tool_call_id():
    """Events without tool_call_id are skipped."""
    events = [
        {
            "ts": "2026-01-01T00:00:01.000+00:00",
            "event": "tool:post",
            "data": {"raw": {}},
        },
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
    assert info is not None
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
    assert info is not None
    assert info["success"] is False


def test_extract_delegation_non_delegation_event():
    event = {"event": "llm:request", "data": {}}
    assert extract_delegation_info(event) is None


# --- detect_turns ---

from amplifier_module_tool_timing_analysis.parser import detect_turns  # noqa: E402


def test_detect_turns_single_turn():
    """Single turn with prompt:submit and prompt:complete bookends."""
    events = [
        {"ts": "2026-01-01T00:00:00+00:00", "event": "session:start", "data": {}},
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "Hello world"},
        },
        {"ts": "2026-01-01T00:00:02+00:00", "event": "llm:request", "data": {}},
        {
            "ts": "2026-01-01T00:00:07+00:00",
            "event": "llm:response",
            "duration_ms": 4500,
            "data": {"usage": {"input": 100, "output": 50}},
        },
        {
            "ts": "2026-01-01T00:00:08+00:00",
            "event": "prompt:complete",
            "data": {"prompt": "Hello world"},
        },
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
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "First"},
        },
        {"ts": "2026-01-01T00:00:05+00:00", "event": "prompt:complete", "data": {}},
        {
            "ts": "2026-01-01T00:00:10+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "Second"},
        },
        {"ts": "2026-01-01T00:00:15+00:00", "event": "prompt:complete", "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns) == 2
    assert turns[0]["prompt"] == "First"
    assert turns[1]["prompt"] == "Second"


def test_detect_turns_active_turn_no_complete():
    """Turn without prompt:complete is marked as active."""
    events = [
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "In progress"},
        },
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
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "Hello"},
        },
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
    assert turns[0]["prompt"] == "(no prompt \u2014 background/automated session)"


def test_detect_turns_empty():
    turns = detect_turns([])
    assert turns == []


def test_detect_turns_prompt_truncated():
    """Long prompts are truncated to 100 chars."""
    events = [
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "A" * 200},
        },
        {"ts": "2026-01-01T00:00:05+00:00", "event": "prompt:complete", "data": {}},
    ]
    turns = detect_turns(events)
    assert len(turns[0]["prompt"]) <= 103  # 100 + "..."
