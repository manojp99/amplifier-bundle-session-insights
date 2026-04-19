# Timing Analysis Tool Reference

## Event Types Used

| Category | Events | Used For |
|----------|--------|----------|
| Turn boundaries | `prompt:submit`, `prompt:complete` | Detecting turn start/end |
| LLM | `llm:request`, `llm:response` | LLM call duration (uses top-level `duration_ms`) |
| Tools | `tool:pre`, `tool:post` | Tool call duration (paired by `tool_call_id`) |
| Delegation | `delegate:agent_spawned`, `delegate:agent_completed` | Child agent tracking |
| Session | `session:start`, `session:end`, `session:resume` | Session lifecycle |

## Duration Computation

- **LLM calls**: `llm:response` has top-level `duration_ms` field (milliseconds)
- **Tool calls**: Paired `tool:pre` → `tool:post` by `data.tool_call_id`, duration = timestamp diff
- **Event-to-event**: Each event's "duration" = time until the next event in the same session
- **Turn duration**: `prompt:submit` timestamp → `prompt:complete` timestamp
- **Idle time**: Gaps > 60s between turns are excluded from active time

## Recursion

Child sessions are discovered from `delegate:agent_spawned` events (`data.sub_session_id`). They live in the same project's `sessions/` directory. Analysis recurses up to `max_depth` (default 3, max 4). When depth limit is hit, `depth_limit_hit: true` is set.

## Output Size

Output is budgeted for LLM context:
- No raw event payloads
- Tool calls summarized (count + total time per tool)
- LLM calls listed individually (fewer, more expensive)
- Bottlenecks capped at 10 per level
- Turn prompts truncated to 100 chars
