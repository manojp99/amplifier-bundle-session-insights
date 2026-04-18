"""Tests for module mount contract."""

import json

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


# ---------------------------------------------------------------------------
# E2E execute() tests (Task 8)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_tool_execute_with_path(tmp_path):
    """Full E2E: mount tool, create session data, execute, verify JSON output."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()
    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]

    # Create a synthetic session on disk
    session_dir = tmp_path / "test-session"
    session_dir.mkdir()

    events = [
        {
            "ts": "2026-01-01T00:00:00+00:00",
            "event": "session:start",
            "data": {},
            "session_id": "s1",
            "lvl": "INFO",
        },
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "Hello"},
            "session_id": "s1",
            "lvl": "INFO",
        },
        {
            "ts": "2026-01-01T00:00:05+00:00",
            "event": "llm:response",
            "data": {"usage": {"input": 100, "output": 50}},
            "duration_ms": 3500,
            "session_id": "s1",
            "lvl": "INFO",
        },
        {
            "ts": "2026-01-01T00:00:06+00:00",
            "event": "prompt:complete",
            "data": {},
            "session_id": "s1",
            "lvl": "INFO",
        },
    ]
    with open(session_dir / "events.jsonl", "w") as f:
        for e in events:
            f.write(json.dumps(e) + "\n")
    with open(session_dir / "metadata.json", "w") as f:
        json.dump({"session_id": "s1", "name": "E2E Test"}, f)

    result = await tool.execute({"path": str(session_dir)})

    assert result.success is True
    # output must be a JSON string (not a dict)
    assert isinstance(result.output, str), (
        f"expected str output, got {type(result.output).__name__}"
    )
    data = json.loads(result.output)
    assert data["name"] == "E2E Test"
    assert data["summary"]["turn_count"] == 1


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
    """max_depth > 4 should be clamped to 4 and still succeed."""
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


@pytest.mark.asyncio
async def test_tool_execute_output_is_valid_json(tmp_path):
    """execute() success output must be valid JSON parseable by json.loads."""
    from amplifier_module_tool_timing_analysis import mount

    coordinator = MagicMock()
    coordinator.mount = AsyncMock()
    await mount(coordinator)

    tool = coordinator.mount.call_args[0][1]

    session_dir = tmp_path / "json-check"
    session_dir.mkdir()
    (session_dir / "events.jsonl").write_text("")
    (session_dir / "metadata.json").write_text(
        '{"session_id": "y", "name": "JSON check"}'
    )

    result = await tool.execute({"path": str(session_dir)})

    assert result.success is True
    parsed = json.loads(result.output)
    assert isinstance(parsed, dict)
    assert parsed["name"] == "JSON check"
