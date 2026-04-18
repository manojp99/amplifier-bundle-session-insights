"""Amplifier tool module for session timing analysis."""

import json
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

            return ToolResult(
                success=True,
                output=json.dumps(result, separators=(",", ": ")),
            )

        except FileNotFoundError as e:
            return ToolResult(success=False, output=str(e))
        except Exception as e:
            logger.exception("Timing analysis failed")
            return ToolResult(success=False, output=f"Analysis failed: {e}")


async def mount(
    coordinator: Any, config: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Mount the timing analysis tool."""
    tool = TimingAnalysisTool()
    await coordinator.mount("tools", tool, name=tool.name)
    logger.info("tool-timing-analysis mounted: registered 'timing_analysis'")
    return {
        "name": "tool-timing-analysis",
        "version": "0.1.0",
        "provides": ["timing_analysis"],
    }
