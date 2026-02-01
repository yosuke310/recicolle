"""Session management for service authentication."""

from pathlib import Path


SESSION_FILE_NAME = "state.json"
DEFAULT_SESSION_BASE_DIR = Path(__file__).parent.parent / "session"


def get_session_path(service_name: str, session_dir: Path | None = None) -> Path:
    """Get the path to the session file for a specific service.

    Args:
        service_name: The name of the service (e.g., "amazon", "note").
        session_dir: Optional custom session base directory.

    Returns:
        Path to the session state file.
    """
    base_dir = session_dir if session_dir is not None else DEFAULT_SESSION_BASE_DIR
    service_dir = base_dir / f"{service_name}_session"
    return service_dir / SESSION_FILE_NAME


def session_exists(service_name: str, session_dir: Path | None = None) -> bool:
    """Check if a saved session exists for a service.

    Args:
        service_name: The name of the service.
        session_dir: Optional custom session base directory.

    Returns:
        True if a session file exists, False otherwise.
    """
    session_path = get_session_path(service_name, session_dir)
    return session_path.exists()
