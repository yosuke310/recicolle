"""Tests for session management module."""

from pathlib import Path

import pytest

from src.session import (
    SESSION_FILE_NAME,
    get_session_path,
    session_exists,
)


class TestGetSessionPath:
    """Tests for get_session_path function."""

    def test_get_session_path_default(self) -> None:
        """Should return default session path."""
        path = get_session_path("amazon")

        assert path.name == SESSION_FILE_NAME
        assert "session" in str(path)
        assert "amazon_session" in str(path)

    def test_get_session_path_custom_dir(self, tmp_path: Path) -> None:
        """Should use custom session directory."""
        path = get_session_path("note", session_dir=tmp_path)

        assert path.parent == tmp_path / "note_session"
        assert path.name == SESSION_FILE_NAME


class TestSessionExists:
    """Tests for session_exists function."""

    def test_session_exists_false_when_no_file(self, tmp_path: Path) -> None:
        """Should return False when session file doesn't exist."""
        result = session_exists("amazon", session_dir=tmp_path)

        assert result is False

    def test_session_exists_true_when_file_exists(self, tmp_path: Path) -> None:
        """Should return True when session file exists."""
        session_file = tmp_path / "amazon_session" / SESSION_FILE_NAME
        session_file.parent.mkdir(parents=True)
        session_file.write_text("{}")

        result = session_exists("amazon", session_dir=tmp_path)

        assert result is True
