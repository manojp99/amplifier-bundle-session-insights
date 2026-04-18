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
    events = _make_events(
        [
            (0, "session:start"),
            (1, "prompt:submit", {"prompt": "Hello world"}),
            (2, "llm:request", {"provider": "anthropic", "model": "claude-opus-4-6"}),
            (
                7,
                "llm:response",
                {"usage": {"input": 100, "output": 50}, "provider": "anthropic"},
                {"duration_ms": 4500},
            ),
            (8, "prompt:complete", {}),
        ]
    )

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
    events = _make_events(
        [
            (0, "session:start"),
            (1, "prompt:submit", {"prompt": "Turn 1"}),
            (2, "llm:request", {"provider": "anthropic"}),
            (
                5,
                "llm:response",
                {"usage": {"input": 50, "output": 25}},
                {"duration_ms": 2500},
            ),
            (6, "prompt:complete", {}),
            (60, "prompt:submit", {"prompt": "Turn 2"}),
            (61, "llm:request", {"provider": "anthropic"}),
            (
                70,
                "llm:response",
                {"usage": {"input": 80, "output": 40}},
                {"duration_ms": 8000},
            ),
            (71, "prompt:complete", {}),
        ]
    )

    result = analyze_session(events, metadata={})

    assert result["summary"]["turn_count"] == 2
    assert result["summary"]["llm_calls"] == 2
    assert len(result["turns"]) == 2
    assert result["turns"][0]["prompt"] == "Turn 1"
    assert result["turns"][1]["prompt"] == "Turn 2"


def test_analyze_with_tool_calls():
    """Session with tool calls — verifies tool_calls_summary."""
    events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Read some files"}),
            (2, "tool:pre", {"tool_call_id": "tc1", "tool_name": "read_file"}),
            (2.5, "tool:post", {"tool_call_id": "tc1", "tool_name": "read_file"}),
            (3, "tool:pre", {"tool_call_id": "tc2", "tool_name": "read_file"}),
            (3.3, "tool:post", {"tool_call_id": "tc2", "tool_name": "read_file"}),
            (4, "tool:pre", {"tool_call_id": "tc3", "tool_name": "grep"}),
            (5, "tool:post", {"tool_call_id": "tc3", "tool_name": "grep"}),
            (6, "prompt:complete", {}),
        ]
    )

    result = analyze_session(events, metadata={})
    turn = result["turns"][0]

    assert turn["tool_calls_summary"]["count"] == 3
    by_tool = {t["tool"]: t for t in turn["tool_calls_summary"]["by_tool"]}
    assert by_tool["read_file"]["count"] == 2
    assert by_tool["grep"]["count"] == 1


def test_analyze_time_budget():
    """Time budget percentages should sum to approximately 100%."""
    events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Test"}),
            (2, "llm:request", {"provider": "anthropic"}),
            (
                7,
                "llm:response",
                {"usage": {"input": 100, "output": 50}},
                {"duration_ms": 4500},
            ),
            (8, "tool:pre", {"tool_call_id": "tc1", "tool_name": "bash"}),
            (10, "tool:post", {"tool_call_id": "tc1", "tool_name": "bash"}),
            (11, "prompt:complete", {}),
        ]
    )

    result = analyze_session(events, metadata={})
    budget = result["time_budget"]

    total_pct = (
        budget["llm_pct"]
        + budget["tools_pct"]
        + budget["delegation_pct"]
        + budget["overhead_pct"]
    )
    assert 95 <= total_pct <= 105


def test_analyze_idle_time_detection():
    """Idle time between turns should be detected."""
    events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "First"}),
            (5, "prompt:complete", {}),
            (305, "prompt:submit", {"prompt": "Second"}),
            (310, "prompt:complete", {}),
        ]
    )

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
    events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Test"}),
            (2, "llm:request", {"provider": "anthropic"}),
            (
                4,
                "llm:response",
                {"usage": {"input": 50, "output": 25}},
                {"duration_ms": 1500},
            ),
            (5, "llm:request", {"provider": "anthropic"}),
            (
                15,
                "llm:response",
                {"usage": {"input": 100, "output": 50}},
                {"duration_ms": 9000},
            ),
            (16, "tool:pre", {"tool_call_id": "tc1", "tool_name": "bash"}),
            (21, "tool:post", {"tool_call_id": "tc1", "tool_name": "bash"}),
            (22, "prompt:complete", {}),
        ]
    )

    result = analyze_session(events, metadata={})
    bottlenecks = result["bottlenecks"]

    assert len(bottlenecks) >= 2
    assert bottlenecks[0]["duration_s"] >= bottlenecks[1]["duration_s"]
    assert bottlenecks[0]["duration_s"] == 9.0


def test_analyze_session_id_from_events():
    """session_id should come from events if not in metadata."""
    events = _make_events(
        [
            (0, "session:start"),
        ]
    )
    result = analyze_session(events, metadata={})
    assert result["session_id"] == "test-session"


def test_analyze_token_counts():
    """Token usage should be summed from all llm:response events."""
    events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Test"}),
            (2, "llm:request", {}),
            (
                5,
                "llm:response",
                {"usage": {"input": 100, "output": 50}},
                {"duration_ms": 2000},
            ),
            (6, "llm:request", {}),
            (
                10,
                "llm:response",
                {"usage": {"input": 200, "output": 80}},
                {"duration_ms": 3000},
            ),
            (11, "prompt:complete", {}),
        ]
    )

    result = analyze_session(events, metadata={})
    assert result["summary"]["total_input_tokens"] == 300
    assert result["summary"]["total_output_tokens"] == 130


# --- Task 6: Recursive child session analysis ---


def test_analyze_with_delegation_and_child_resolver():
    """Delegation with child resolver resolves child session."""
    parent_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Delegate something"}),
            (
                2,
                "delegate:agent_spawned",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-abc",
                },
            ),
            (
                30,
                "delegate:agent_completed",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-abc",
                    "success": True,
                },
            ),
            (31, "prompt:complete", {}),
        ]
    )

    child_events = _make_events(
        [
            (0, "session:start"),
            (1, "prompt:submit", {"prompt": "Child task"}),
            (2, "llm:request", {"provider": "anthropic"}),
            (
                5,
                "llm:response",
                {"usage": {"input": 100, "output": 50}},
                {"duration_ms": 2500},
            ),
            (6, "prompt:complete", {}),
        ]
    )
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
    parent_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Root task"}),
            (
                2,
                "delegate:agent_spawned",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-abc",
                },
            ),
            (
                30,
                "delegate:agent_completed",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-abc",
                    "success": True,
                },
            ),
            (31, "prompt:complete", {}),
        ]
    )

    child_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Child task"}),
            (2, "llm:request", {}),
            (
                5,
                "llm:response",
                {"usage": {"input": 50, "output": 25}},
                {"duration_ms": 2000},
            ),
            (6, "prompt:complete", {}),
        ]
    )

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
    parent_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Root task"}),
            (
                2,
                "delegate:agent_spawned",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "missing-child",
                },
            ),
            (
                30,
                "delegate:agent_completed",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "missing-child",
                    "success": True,
                },
            ),
            (31, "prompt:complete", {}),
        ]
    )

    def child_resolver(sub_session_id):
        return None

    result = analyze_session(
        parent_events, metadata={}, child_resolver=child_resolver, max_depth=3
    )

    deleg = result["turns"][0]["delegations"][0]
    assert deleg.get("error") == "child session not found"


def test_analyze_no_child_resolver():
    """Without child_resolver, delegations don't recurse."""
    parent_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Root task"}),
            (
                2,
                "delegate:agent_spawned",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-abc",
                },
            ),
            (
                30,
                "delegate:agent_completed",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-abc",
                    "success": True,
                },
            ),
            (31, "prompt:complete", {}),
        ]
    )

    result = analyze_session(parent_events, metadata={}, child_resolver=None)

    deleg = result["turns"][0]["delegations"][0]
    assert "summary" not in deleg
    assert deleg["agent"] == "foundation:explorer"


def test_analyze_tree_counts_include_children():
    """tree_events and tree_agents should include child sessions."""
    parent_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Root"}),
            (
                2,
                "delegate:agent_spawned",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-1",
                },
            ),
            (
                30,
                "delegate:agent_completed",
                {
                    "agent": "foundation:explorer",
                    "sub_session_id": "child-1",
                    "success": True,
                },
            ),
            (31, "prompt:complete", {}),
        ]
    )

    child_events = _make_events(
        [
            (1, "prompt:submit", {"prompt": "Child"}),
            (5, "prompt:complete", {}),
        ]
    )

    def child_resolver(sub_session_id):
        return child_events if sub_session_id == "child-1" else None

    result = analyze_session(
        parent_events, metadata={}, child_resolver=child_resolver, max_depth=3
    )

    assert result["summary"]["tree_events"] > result["summary"]["total_events"]
    assert result["summary"]["tree_agents"] >= 1
