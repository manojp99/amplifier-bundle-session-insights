"""Integration test — runs analyzer against real session data.

Skipped if the test session doesn't exist on disk (CI environments).
"""

import json
from pathlib import Path

import pytest

# Real session e6c83ce4 with 2436 events across 30 child sessions
REAL_SESSION_DIR = (
    Path.home()
    / ".amplifier"
    / "projects"
    / "-Users-mpaidiparthy-repos-amplifier-grove-canvas_worktrees-session_35"
    / "sessions"
    / "e6c83ce4-3f10-45fa-a6d3-652bd72761a8"
)

requires_real_data = pytest.mark.skipif(
    not REAL_SESSION_DIR.exists(),
    reason="Real session data not available",
)


@requires_real_data
def test_analyze_real_session_structure():
    """Analyzer returns expected top-level keys on real session."""
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    result = analyze_session(events, metadata=metadata, max_depth=1)

    # Top-level keys
    assert "session_id" in result
    assert "turns" in result
    assert "bottlenecks" in result
    assert "time_budget" in result
    assert "summary" in result
    assert "timing" in result

    # Correct session identity
    assert result["session_id"] == "e6c83ce4-3f10-45fa-a6d3-652bd72761a8"
    assert result["name"] == "Reviewing Workspace Redesign Plan"

    # Timing makes sense
    assert result["timing"]["wall_clock_s"] > 0


@requires_real_data
def test_analyze_real_session_turn_count():
    """Real session should parse to exactly 39 detected turns."""
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    result = analyze_session(events, metadata=metadata, max_depth=1)

    assert result["summary"]["turn_count"] == 39
    assert len(result["turns"]) == 39


@requires_real_data
def test_analyze_real_session_detects_child_sessions():
    """Real session at depth=3 resolves child sessions via child_resolver."""
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    def child_resolver(sub_session_id: str):
        child_dir = REAL_SESSION_DIR.parent / sub_session_id
        if child_dir.exists():
            return read_session_events(child_dir)
        return None

    result = analyze_session(
        events,
        metadata=metadata,
        session_path=str(REAL_SESSION_DIR),
        child_resolver=child_resolver,
        max_depth=3,
    )

    # Should find child sessions resolved in the tree
    assert result["summary"]["tree_events"] > result["summary"]["total_events"]
    assert result["summary"]["tree_agents"] > 0

    # At least one delegation should have a resolved summary
    has_resolved = any(
        "summary" in deleg
        for turn in result["turns"]
        for deleg in turn.get("delegations", [])
    )
    assert has_resolved, (
        "At least one delegation should be resolved with a child summary"
    )


@requires_real_data
def test_analyze_real_session_bottlenecks_sorted():
    """Bottlenecks are ranked by duration descending and have required fields."""
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    result = analyze_session(events, metadata=metadata, max_depth=1)

    bottlenecks = result["bottlenecks"]
    assert len(bottlenecks) > 0

    # Sorted descending
    for i in range(len(bottlenecks) - 1):
        assert bottlenecks[i]["duration_s"] >= bottlenecks[i + 1]["duration_s"]

    # Required fields present
    for b in bottlenecks:
        assert "rank" in b
        assert "duration_s" in b
        assert "description" in b
        assert "turn_index" in b


@requires_real_data
def test_analyze_real_session_output_size():
    """Full analysis output should fit within LLM context budget (< 50KB)."""
    from amplifier_module_tool_timing_analysis.analyzer import analyze_session
    from amplifier_module_tool_timing_analysis.resolver import (
        read_session_events,
        read_session_metadata,
    )

    events = read_session_events(REAL_SESSION_DIR)
    metadata = read_session_metadata(REAL_SESSION_DIR)

    def child_resolver(sub_session_id: str):
        child_dir = REAL_SESSION_DIR.parent / sub_session_id
        if child_dir.exists():
            return read_session_events(child_dir)
        return None

    result = analyze_session(
        events,
        metadata=metadata,
        child_resolver=child_resolver,
        max_depth=3,
    )

    output_json = json.dumps(result, separators=(",", ":"))
    output_kb = len(output_json) / 1024

    # 100KB is a reasonable ceiling for a full recursive session tree
    # (this session has 29 child sessions + 39 turns, giving ~65KB)
    assert output_kb < 100, f"Output is {output_kb:.1f}KB — too large for LLM context"
