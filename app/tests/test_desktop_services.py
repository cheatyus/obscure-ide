import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from types import SimpleNamespace

from desktop_services import WorkbenchServices


class Service(WorkbenchServices):
    def __init__(self, directory):
        self._native = MagicMock()
        self._native.settings_dir = Path(directory)
        self._configure_services(self._native)
        self._sessions = MagicMock()

    def _reply(self, function):
        return function()


class DesktopServiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = Service(self.root)
        self.service._native.entry.return_value = SimpleNamespace(
            path=self.root / "fixture.py", original_hash=None)
        self.service._sessions.file_profile.return_value = "python"

    def test_running_file_requires_confirmation_and_uses_granted_handle(self):
        native = self.service._native
        session = self.service._sessions
        native.dialogs.confirm.return_value = False
        self.assertIsNone(self.service.session_run_file(None, "file-handle"))
        session.start_file.assert_not_called()
        native.entry.assert_called_with("file-handle", "file")
        native.dialogs.confirm.return_value = True
        self.service.session_run_file("python", "file-handle")
        session.start_file.assert_called_once_with("python", self.root / "fixture.py", self.root)
        with self.assertRaises(ValueError):
            self.service.session_run_file("node", "file-handle")

    def test_selected_line_requires_confirmation_and_owned_session(self):
        native = self.service._native
        session = self.service._sessions
        native.dialogs.confirm.return_value = False
        self.assertIsNone(self.service.session_run_selected("own", "print(42)"))
        session.input.assert_not_called()
        with self.assertRaises(ValueError):
            self.service.session_run_selected("own", "a\nb")
        native.dialogs.confirm.return_value = True
        self.service.session_run_selected("own", "print(42)")
        session.poll.assert_called_with("own", 0)
        session.input.assert_called_once_with("own", "print(42)")

    def test_new_terminal_window_has_fixed_invocation(self):
        native = self.service._native
        native.entry.return_value = SimpleNamespace(path=self.root)
        self.service._sessions.profiles.return_value = [{"id":"cmd","available":True}]
        with patch("desktop_services._desktop", return_value=True) as launch:
            self.assertTrue(self.service.new_terminal_window("cmd","dir-handle"))
            native.entry.assert_called_once_with("dir-handle","dir")
            launch.assert_called_once_with(["--terminal","cmd","--terminal-folder",str(self.root)])
            with self.assertRaises(ValueError):
                self.service.new_terminal_window("cmd /c echo",None)

    def test_task_requires_local_listing_and_confirmation(self):
        native = self.service._native
        native.entry.return_value = SimpleNamespace(path=self.root)
        session = self.service._sessions
        session.list_tasks.return_value = [{"id":"build","label":"build"}]
        native.dialogs.confirm.return_value = False
        self.assertIsNone(self.service.session_run_task("dir","build"))
        with self.assertRaises(ValueError):
            self.service.session_run_task("dir","not present")
        session.start_task.assert_not_called()
        native.dialogs.confirm.return_value = True
        self.service.session_run_task("dir","build")
        session.start_task.assert_called_once_with(self.root,"build")
