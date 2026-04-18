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
        {
            "ts": "2026-01-01T00:00:01+00:00",
            "event": "prompt:submit",
            "data": {"prompt": "Hello"},
        },
        {
            "ts": "2026-01-01T00:00:05+00:00",
            "event": "llm:response",
            "duration_ms": 3000,
            "data": {"usage": {"input": 100, "output": 50}},
        },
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
