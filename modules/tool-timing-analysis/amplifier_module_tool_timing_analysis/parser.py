"""Pure functions for parsing Amplifier session events.

All functions take dicts/lists, not file paths. This makes them fully
testable with synthetic data — no filesystem required.
"""

from datetime import datetime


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
        return [
            {
                "index": 0,
                "prompt": "(no prompt \u2014 background/automated session)",
                "start_index": 0,
                "end_index": len(events) - 1,
                "ts_start": events[0].get("ts"),
                "ts_end": events[-1].get("ts"),
                "is_active": False,
                "preamble_count": 0,
                "events": events,
            }
        ]

    for i, evt in enumerate(events):
        event_type = evt.get("event", "")

        if event_type == "prompt:submit":
            # Close previous turn if still open (back-to-back submits)
            if current_turn is not None:
                current_turn["end_index"] = i - 1
                current_turn["ts_end"] = events[i - 1].get("ts")
                current_turn["is_active"] = True  # no prompt:complete found
                current_turn["events"] = events[current_turn["start_index"] : i]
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
            current_turn["events"] = events[current_turn["start_index"] : i + 1]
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
        current_turn["events"] = events[current_turn["start_index"] :]
        turns.append(current_turn)

    return turns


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
