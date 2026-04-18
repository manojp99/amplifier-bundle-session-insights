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
