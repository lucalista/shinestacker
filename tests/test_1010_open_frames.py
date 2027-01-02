from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QMessageBox

from shinestacker.app import open_frames


@pytest.mark.parametrize(
    ("use_paths", "message"),
    [
        (False, "Can't find processed images to retouch"),
        (True, "Can't find processed images"),
    ],
)
def test_missing_processed_images_warning(monkeypatch, tmp_path, use_paths, message):
    app = MagicMock()
    monkeypatch.setattr(open_frames.QApplication, "instance", lambda: app)
    warning = MagicMock()
    monkeypatch.setattr(open_frames.QMessageBox, "warning", warning)
    editor = MagicMock()

    if use_paths:
        result = open_frames.open_frames(editor, None, str(tmp_path / "missing"))
    else:
        result = open_frames.open_files(editor, [])

    assert result is False
    warning.assert_called_once_with(
        app.activeWindow(), "File Not Found", message, QMessageBox.StandardButton.Ok
    )


def test_missing_directory_without_application_continues(monkeypatch, tmp_path):
    monkeypatch.setattr(open_frames.QApplication, "instance", lambda: None)
    warning = MagicMock()
    monkeypatch.setattr(open_frames.QMessageBox, "warning", warning)
    open_files = MagicMock(return_value=True)
    monkeypatch.setattr(open_frames, "open_files", open_files)
    image = tmp_path / "image.jpg"
    image.touch()
    editor = MagicMock()

    assert open_frames.open_frames(editor, None, f"{tmp_path / 'missing'};{tmp_path}") is True
    open_files.assert_called_once_with(editor, [str(image)])
    warning.assert_not_called()


def test_missing_images_without_application(monkeypatch):
    monkeypatch.setattr(open_frames.QApplication, "instance", lambda: None)
    warning = MagicMock()
    monkeypatch.setattr(open_frames.QMessageBox, "warning", warning)

    assert open_frames.open_files(MagicMock(), []) is False
    warning.assert_not_called()
