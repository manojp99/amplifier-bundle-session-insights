"""Filesystem I/O for reading session data.

Thin wrapper around file operations. All parsing logic lives in parser.py.
"""

import json
from pathlib import Path


def resolve_session_path(
    session_id: str,
    project_slug: str,
    projects_dir: Path | None = None,
) -> Path:
    """Resolve a session ID + project slug to a session directory path.

    Args:
        session_id: The session UUID or child session ID.
        project_slug: The project directory name (slug).
        projects_dir: Base projects directory. Defaults to ~/.amplifier/projects/.

    Returns:
        Path to the session directory.

    Raises:
        FileNotFoundError: If the session directory doesn't exist.
    """
    if projects_dir is None:
        projects_dir = Path.home() / ".amplifier" / "projects"

    session_dir = projects_dir / project_slug / "sessions" / session_id

    if not session_dir.exists():
        raise FileNotFoundError(f"Session not found: {session_dir}")

    return session_dir


def read_session_events(session_dir: Path) -> list[dict]:
    """Read all events from a session's events.jsonl.

    Skips malformed JSON lines. Returns empty list if file missing or empty.
    """
    events_file = session_dir / "events.jsonl"

    if not events_file.exists():
        return []

    events = []
    with open(events_file, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    return events


def read_session_metadata(session_dir: Path) -> dict:
    """Read metadata.json for a session. Returns empty dict if missing."""
    meta_file = session_dir / "metadata.json"

    if not meta_file.exists():
        return {}

    try:
        with open(meta_file, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def resolve_and_read(
    path: str | None = None,
    session_id: str | None = None,
    project_slug: str | None = None,
    projects_dir: Path | None = None,
) -> tuple[Path, list[dict], dict]:
    """Resolve session path and read events + metadata.

    Args:
        path: Direct path to session directory (preferred).
        session_id: Session ID (requires project_slug).
        project_slug: Project slug (required with session_id).
        projects_dir: Override for projects base directory.

    Returns:
        Tuple of (session_path, events, metadata).

    Raises:
        FileNotFoundError: If session directory doesn't exist.
    """
    if path:
        session_dir = Path(path)
        if not session_dir.exists():
            raise FileNotFoundError(f"Session not found at path: {path}")
    else:
        if session_id is None or project_slug is None:
            raise ValueError(
                "session_id and project_slug are required when path is not provided"
            )
        session_dir = resolve_session_path(
            session_id=session_id,
            project_slug=project_slug,
            projects_dir=projects_dir,
        )

    events = read_session_events(session_dir)
    metadata = read_session_metadata(session_dir)

    return session_dir, events, metadata
