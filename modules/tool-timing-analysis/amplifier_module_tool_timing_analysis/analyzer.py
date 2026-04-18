"""Core session analysis engine.

Takes a list of event dicts (already parsed from JSONL) and returns
a fully pre-computed timing tree dict suitable for LLM consumption.

The entry point is analyze_session(). Core logic is pure — it takes
lists of event dicts, not file paths, making it fully testable with
synthetic data.
"""

from __future__ import annotations

from typing import Callable

from .parser import (
    detect_turns,
    extract_delegation_info,
    pair_tool_calls,
    parse_timestamp,
)


def analyze_session(
    events: list[dict],
    metadata: dict | None = None,
    session_path: str | None = None,
    child_resolver: Callable[[str], list[dict] | None] | None = None,
    max_depth: int = 3,
    _current_depth: int = 0,
) -> dict:
    """Analyze a session and return a fully pre-computed timing tree.

    Args:
        events: List of event dicts from events.jsonl.
        metadata: Session metadata dict (from metadata.json). Optional.
        session_path: Path string for the session directory. Optional.
        child_resolver: Optional callable ``(session_id) -> list[dict] | None``
            for loading child session events. If None, delegations are recorded
            but not recursed into.
        max_depth: Maximum recursion depth for child sessions (default 3, max 4).
        _current_depth: Internal — current recursion depth, starts at 0.

    Returns:
        Fully pre-computed timing tree dict.
    """
    if metadata is None:
        metadata = {}

    if not events:
        return _empty_result(metadata, session_path)

    # --- Session identity ---
    session_id = metadata.get("session_id") or _extract_session_id(events)
    name = metadata.get("name", "")

    # --- Core parsing ---
    turns = detect_turns(events)

    # --- Per-turn analysis ---
    depth_limit_hit = False
    max_depth_used = _current_depth
    analyzed_turns: list[dict] = []

    for turn in turns:
        turn_result, child_max_depth, child_limit = _analyze_turn(
            turn=turn,
            child_resolver=child_resolver,
            max_depth=max_depth,
            current_depth=_current_depth,
        )
        analyzed_turns.append(turn_result)
        max_depth_used = max(max_depth_used, child_max_depth)
        if child_limit:
            depth_limit_hit = True

    # --- Session-level summaries ---
    timing = _compute_timing(events, turns)
    time_budget = _compute_time_budget(analyzed_turns, timing["active_s"])
    bottlenecks = _collect_bottlenecks(analyzed_turns, timing["active_s"])
    summary = _compute_summary(events, analyzed_turns)

    return {
        "session_id": session_id or "",
        "name": name,
        "path": session_path,
        "summary": summary,
        "timing": timing,
        "time_budget": time_budget,
        "depth_limit_hit": depth_limit_hit,
        "max_depth_used": max_depth_used,
        "bottlenecks": bottlenecks,
        "turns": analyzed_turns,
    }


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _extract_session_id(events: list[dict]) -> str | None:
    """Pull session_id from the first event that has one."""
    for e in events:
        sid = e.get("session_id")
        if sid:
            return sid
    return None


def _analyze_turn(
    turn: dict,
    child_resolver: Callable[[str], list[dict] | None] | None,
    max_depth: int,
    current_depth: int,
) -> tuple[dict, int, bool]:
    """Analyze one turn.

    Returns:
        (turn_result_dict, max_depth_used, depth_limit_hit)
    """
    turn_events = turn.get("events", [])

    llm_calls = _extract_llm_calls(turn_events)
    tool_pairs = pair_tool_calls(turn_events)
    tool_summary = _build_tool_summary(tool_pairs)
    delegations, max_child_depth, depth_limit = _extract_delegations(
        turn_events=turn_events,
        child_resolver=child_resolver,
        max_depth=max_depth,
        current_depth=current_depth,
    )

    # Turn wall-clock duration
    duration_s = _ts_diff_s(turn.get("ts_start"), turn.get("ts_end"))

    # Per-turn time budget
    llm_s = sum(c["duration_s"] for c in llm_calls)
    tools_s = tool_summary["total_s"]
    delegation_s = sum(d.get("duration_s", 0.0) for d in delegations)
    overhead_s = max(duration_s - llm_s - tools_s - delegation_s, 0.0)

    def _pct(val: float) -> float:
        return round(val / duration_s * 100, 1) if duration_s > 0 else 0.0

    turn_budget = {
        "llm_s": round(llm_s, 3),
        "llm_pct": _pct(llm_s),
        "tools_s": round(tools_s, 3),
        "tools_pct": _pct(tools_s),
        "delegation_s": round(delegation_s, 3),
        "delegation_pct": _pct(delegation_s),
        "overhead_s": round(overhead_s, 3),
        "overhead_pct": _pct(overhead_s),
    }

    turn_result = {
        "index": turn["index"],
        "prompt": turn["prompt"],
        "ts_start": turn.get("ts_start"),
        "ts_end": turn.get("ts_end"),
        "duration_s": round(duration_s, 3),
        "is_active": turn.get("is_active", False),
        "time_budget": turn_budget,
        "llm_calls": llm_calls,
        "tool_calls_summary": tool_summary,
        "delegations": delegations,
    }

    return turn_result, max_child_depth, depth_limit


def _extract_llm_calls(events: list[dict]) -> list[dict]:
    """Pair llm:request / llm:response in order and extract call metadata."""
    calls: list[dict] = []
    iteration = 0
    pending_request: dict | None = None

    for evt in events:
        event_type = evt.get("event", "")
        if event_type == "llm:request":
            pending_request = evt
        elif event_type == "llm:response" and pending_request is not None:
            iteration += 1
            duration_ms = float(evt.get("duration_ms", 0))
            data = evt.get("data", {})
            req_data = pending_request.get("data", {})
            usage = data.get("usage", {})
            provider = data.get("provider") or req_data.get("provider", "")
            model = data.get("model") or req_data.get("model", "")
            calls.append(
                {
                    "iteration": iteration,
                    "duration_s": round(duration_ms / 1000, 3),
                    "provider": provider,
                    "model": model,
                    "input_tokens": usage.get("input", 0),
                    "output_tokens": usage.get("output", 0),
                }
            )
            pending_request = None

    return calls


def _extract_delegations(
    turn_events: list[dict],
    child_resolver: Callable[[str], list[dict] | None] | None,
    max_depth: int,
    current_depth: int,
) -> tuple[list[dict], int, bool]:
    """Extract and (optionally) recurse into delegations found in turn_events.

    Returns:
        (delegations_list, max_depth_used, depth_limit_hit)
    """
    # First pass: collect spawned events keyed by sub_session_id
    spawned: dict[str, dict] = {}  # sid -> {"info": ..., "evt": ...}
    completed: dict[str, dict] = {}  # sid -> {"info": ..., "evt": ...}

    for evt in turn_events:
        info = extract_delegation_info(evt)
        if info is None:
            continue
        sid = info.get("sub_session_id", "")
        if not sid:
            continue
        if info["type"] == "spawned":
            spawned[sid] = {"info": info, "evt": evt}
        elif info["type"] in ("completed", "error"):
            completed[sid] = {"info": info, "evt": evt}

    delegations: list[dict] = []
    depth_limit_hit = False
    max_depth_used = current_depth

    # Build delegation records for matched pairs (spawned + completed)
    for sid, spawn_data in spawned.items():
        spawn_info = spawn_data["info"]
        spawn_evt = spawn_data["evt"]

        comp_data = completed.get(sid)
        success: bool | None = None
        duration_s = 0.0

        if comp_data:
            comp_info = comp_data["info"]
            comp_evt = comp_data["evt"]
            success = comp_info.get("success")
            duration_s = _ts_diff_s(spawn_evt.get("ts"), comp_evt.get("ts"))

        deleg: dict = {
            "agent": spawn_info["agent"],
            "session_id": sid,
            "duration_s": round(duration_s, 3),
            "success": success,
            "depth": current_depth + 1,
        }

        # Recurse or mark depth-limited
        if current_depth + 1 >= max_depth:
            deleg["depth_limited"] = True
            depth_limit_hit = True
        elif child_resolver is not None:
            child_events = child_resolver(sid)
            if child_events is None:
                deleg["error"] = "child session not found"
            else:
                child_result = analyze_session(
                    events=child_events,
                    metadata={},
                    child_resolver=child_resolver,
                    max_depth=max_depth,
                    _current_depth=current_depth + 1,
                )
                max_depth_used = max(max_depth_used, child_result["max_depth_used"])
                if child_result["depth_limit_hit"]:
                    depth_limit_hit = True
                child_sum = child_result["summary"]
                child_budget = child_result["time_budget"]
                deleg["summary"] = {
                    "turn_count": child_sum["turn_count"],
                    "total_events": child_sum["total_events"],
                    "tree_events": child_sum["tree_events"],
                    "tree_agents": child_sum["tree_agents"],
                    "llm_calls": child_sum["llm_calls"],
                    "tree_llm_calls": child_sum["tree_llm_calls"],
                    "tool_calls": child_sum["tool_calls"],
                    "tree_tool_calls": child_sum["tree_tool_calls"],
                    "llm_s": child_budget["llm_s"],
                    "llm_pct": child_budget["llm_pct"],
                    "tools_s": child_budget["tools_s"],
                    "tools_pct": child_budget["tools_pct"],
                }

        delegations.append(deleg)

    # Add unmatched completed events (shouldn't happen in well-formed sessions)
    for sid, comp_data in completed.items():
        if sid not in spawned:
            comp_info = comp_data["info"]
            delegations.append(
                {
                    "agent": comp_info["agent"],
                    "session_id": sid,
                    "duration_s": 0.0,
                    "success": comp_info.get("success"),
                    "depth": current_depth + 1,
                }
            )

    return delegations, max_depth_used, depth_limit_hit


def _build_tool_summary(tool_pairs: dict[str, dict]) -> dict:
    """Aggregate tool call pairs into a summary dict."""
    if not tool_pairs:
        return {"count": 0, "total_s": 0.0, "by_tool": []}

    by_tool: dict[str, dict] = {}
    for _tcid, pair in tool_pairs.items():
        name = pair["tool_name"]
        duration_s = pair["duration_ms"] / 1000.0
        if name not in by_tool:
            by_tool[name] = {"tool": name, "count": 0, "total_s": 0.0}
        by_tool[name]["count"] += 1
        by_tool[name]["total_s"] += duration_s

    # Round and sort by total duration descending
    by_tool_list = sorted(by_tool.values(), key=lambda x: x["total_s"], reverse=True)
    for item in by_tool_list:
        item["total_s"] = round(item["total_s"], 3)

    total_s = sum(p["duration_ms"] / 1000.0 for p in tool_pairs.values())
    return {
        "count": len(tool_pairs),
        "total_s": round(total_s, 3),
        "by_tool": by_tool_list,
    }


def _compute_timing(events: list[dict], turns: list[dict]) -> dict:
    """Compute wall-clock time, active time, and idle time for the session."""
    if not events:
        return {"wall_clock_s": 0.0, "active_s": 0.0, "idle_s": 0.0}

    first_ts = events[0].get("ts")
    last_ts = events[-1].get("ts")
    wall_clock_s = max(_ts_diff_s(first_ts, last_ts), 0.0)

    active_s = 0.0
    for turn in turns:
        active_s += max(_ts_diff_s(turn.get("ts_start"), turn.get("ts_end")), 0.0)

    idle_s = max(wall_clock_s - active_s, 0.0)

    result: dict = {
        "wall_clock_s": round(wall_clock_s, 1),
        "active_s": round(active_s, 1),
        "idle_s": round(idle_s, 1),
    }

    if idle_s > 60:
        result["idle_note"] = (
            f"Session had {idle_s:.0f}s idle time between active turns"
        )

    return result


def _compute_time_budget(analyzed_turns: list[dict], active_s: float) -> dict:
    """Roll up per-turn time budgets into a session-level budget."""
    llm_s = sum(t["time_budget"]["llm_s"] for t in analyzed_turns)
    tools_s = sum(t["time_budget"]["tools_s"] for t in analyzed_turns)
    delegation_s = sum(t["time_budget"]["delegation_s"] for t in analyzed_turns)
    overhead_s = sum(t["time_budget"]["overhead_s"] for t in analyzed_turns)

    denom = active_s if active_s > 0 else (llm_s + tools_s + delegation_s + overhead_s)

    def _pct(val: float) -> float:
        return round(val / denom * 100, 1) if denom > 0 else 0.0

    return {
        "llm_s": round(llm_s, 3),
        "llm_pct": _pct(llm_s),
        "tools_s": round(tools_s, 3),
        "tools_pct": _pct(tools_s),
        "delegation_s": round(delegation_s, 3),
        "delegation_pct": _pct(delegation_s),
        "overhead_s": round(overhead_s, 3),
        "overhead_pct": _pct(overhead_s),
    }


def _collect_bottlenecks(analyzed_turns: list[dict], active_s: float) -> list[dict]:
    """Collect and rank the top-10 slowest operations across all turns."""
    candidates: list[dict] = []

    for turn in analyzed_turns:
        turn_idx = turn["index"]
        turn_prompt = turn["prompt"]

        # All LLM calls
        for call in turn["llm_calls"]:
            candidates.append(
                {
                    "rank": 0,
                    "duration_s": call["duration_s"],
                    "pct_of_active": _safe_pct(call["duration_s"], active_s),
                    "event_type": "llm:response",
                    "description": (
                        f"LLM call — {call.get('provider', 'unknown')} "
                        f"(iteration {call['iteration']})"
                    ),
                    "turn_index": turn_idx,
                    "turn_prompt": turn_prompt,
                }
            )

        # Aggregated tool calls that take more than 1 second
        for item in turn["tool_calls_summary"]["by_tool"]:
            if item["total_s"] > 1.0:
                candidates.append(
                    {
                        "rank": 0,
                        "duration_s": item["total_s"],
                        "pct_of_active": _safe_pct(item["total_s"], active_s),
                        "event_type": "tool:post",
                        "description": (
                            f"Tool — {item['tool']} ({item['count']} call(s))"
                        ),
                        "turn_index": turn_idx,
                        "turn_prompt": turn_prompt,
                    }
                )

        # Delegations with non-zero duration
        for deleg in turn["delegations"]:
            d_s = deleg.get("duration_s", 0.0)
            if d_s > 0:
                candidates.append(
                    {
                        "rank": 0,
                        "duration_s": d_s,
                        "pct_of_active": _safe_pct(d_s, active_s),
                        "event_type": "delegate:agent_spawned",
                        "description": f"Delegated to {deleg['agent']}",
                        "turn_index": turn_idx,
                        "turn_prompt": turn_prompt,
                    }
                )

    candidates.sort(key=lambda x: x["duration_s"], reverse=True)
    top = candidates[:10]
    for i, b in enumerate(top):
        b["rank"] = i + 1
    return top


def _compute_summary(events: list[dict], analyzed_turns: list[dict]) -> dict:
    """Compute session-level summary counts including tree aggregates."""
    total_llm_calls = sum(len(t["llm_calls"]) for t in analyzed_turns)
    total_tool_calls = sum(t["tool_calls_summary"]["count"] for t in analyzed_turns)
    total_input_tokens = sum(
        sum(c.get("input_tokens", 0) for c in t["llm_calls"]) for t in analyzed_turns
    )
    total_output_tokens = sum(
        sum(c.get("output_tokens", 0) for c in t["llm_calls"]) for t in analyzed_turns
    )

    # Tree totals: recurse into delegations that have summaries
    tree_events = len(events)
    tree_agents = 0
    tree_llm_calls = total_llm_calls
    tree_tool_calls = total_tool_calls

    for turn in analyzed_turns:
        for deleg in turn["delegations"]:
            if "summary" in deleg:
                child_sum = deleg["summary"]
                tree_events += child_sum.get(
                    "tree_events", child_sum.get("total_events", 0)
                )
                tree_agents += 1 + child_sum.get("tree_agents", 0)
                tree_llm_calls += child_sum.get(
                    "tree_llm_calls", child_sum.get("llm_calls", 0)
                )
                tree_tool_calls += child_sum.get(
                    "tree_tool_calls", child_sum.get("tool_calls", 0)
                )

    return {
        "turn_count": len(analyzed_turns),
        "total_events": len(events),
        "tree_events": tree_events,
        "tree_agents": tree_agents,
        "llm_calls": total_llm_calls,
        "tree_llm_calls": tree_llm_calls,
        "tool_calls": total_tool_calls,
        "tree_tool_calls": tree_tool_calls,
        "total_input_tokens": total_input_tokens,
        "total_output_tokens": total_output_tokens,
    }


def _empty_result(metadata: dict, session_path: str | None) -> dict:
    """Minimal result for a session with no events."""
    return {
        "session_id": metadata.get("session_id", ""),
        "name": metadata.get("name", ""),
        "path": session_path,
        "summary": {
            "turn_count": 0,
            "total_events": 0,
            "tree_events": 0,
            "tree_agents": 0,
            "llm_calls": 0,
            "tree_llm_calls": 0,
            "tool_calls": 0,
            "tree_tool_calls": 0,
            "total_input_tokens": 0,
            "total_output_tokens": 0,
        },
        "timing": {
            "wall_clock_s": 0.0,
            "active_s": 0.0,
            "idle_s": 0.0,
        },
        "time_budget": {
            "llm_s": 0.0,
            "llm_pct": 0.0,
            "tools_s": 0.0,
            "tools_pct": 0.0,
            "delegation_s": 0.0,
            "delegation_pct": 0.0,
            "overhead_s": 0.0,
            "overhead_pct": 0.0,
        },
        "depth_limit_hit": False,
        "max_depth_used": 0,
        "bottlenecks": [],
        "turns": [],
    }


def _ts_diff_s(ts_start: str | None, ts_end: str | None) -> float:
    """Return seconds between two ISO 8601 timestamps. Returns 0.0 on error."""
    if not ts_start or not ts_end:
        return 0.0
    try:
        t1 = parse_timestamp(ts_start)
        t2 = parse_timestamp(ts_end)
        return max((t2 - t1).total_seconds(), 0.0)
    except (ValueError, TypeError):
        return 0.0


def _safe_pct(value: float, total: float) -> float:
    """Compute percentage rounded to 1 decimal, or 0.0 if total is zero."""
    return round(value / total * 100, 1) if total > 0 else 0.0
