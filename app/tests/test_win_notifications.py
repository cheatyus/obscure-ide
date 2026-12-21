from __future__ import annotations

import unittest
from unittest.mock import patch

import win_notifications


class WinNotificationTests(unittest.TestCase):
    def test_chime_wav_builds_valid_pcm_header_for_every_kind(self):
        for kind in ("info", "attention", "error"):
            wav = win_notifications._build_chime_wav(kind)
            self.assertEqual(wav[:4], b"RIFF", kind)
            self.assertEqual(wav[8:12], b"WAVE", kind)
            self.assertGreater(len(wav), 10000, kind)

    def test_badge_png_has_valid_png_signature(self):
        png = win_notifications._make_badge_png(48)
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertGreater(len(png), 200)

    def test_toast_template_silences_windows_system_audio_without_body_logo(self):
        script = win_notifications._TOAST_PS_SCRIPT
        self.assertIn("<audio silent='true'/>", script)
        self.assertIn("ToastGeneric", script)
        self.assertNotIn("appLogoOverride", script)
        self.assertIn("SecurityElement]::Escape", script)

    def test_notify_completion_is_silent_when_window_is_focused(self):
        with (
            patch.object(win_notifications.os, "name", "nt"),
            patch.object(win_notifications, "is_window_focused", return_value=True),
            patch.object(win_notifications, "show_windows_toast") as toast,
            patch.object(win_notifications, "flash_taskbar") as flash,
            patch.object(win_notifications, "play_app_chime") as chime,
        ):
            ok = win_notifications.notify_completion(
                hwnd=999,
                title="Chat concluído",
                body="Resposta pronta",
                kind="info",
            )
            self.assertFalse(ok)
            toast.assert_not_called()
            flash.assert_not_called()
            chime.assert_not_called()

    def test_notify_completion_shows_silent_toast_and_chime_when_unfocused(self):
        with (
            patch.object(win_notifications.os, "name", "nt"),
            patch.object(win_notifications, "is_window_focused", return_value=False),
            patch.object(win_notifications, "show_windows_toast", return_value=True) as toast,
            patch.object(win_notifications, "flash_taskbar", return_value=True) as flash,
            patch.object(win_notifications, "play_app_chime", return_value=True) as chime,
        ):
            ok = win_notifications.notify_completion(
                hwnd=999,
                title="Chat concluído",
                body="Resposta pronta",
                kind="attention",
            )
            self.assertTrue(ok)
            toast.assert_called_once_with("Chat concluído", "Resposta pronta", "attention")
            flash.assert_called_once_with(999)
            chime.assert_called_once_with("attention")

    def test_show_windows_toast_passes_sanitized_env_and_encoded_command(self):
        with (
            patch.object(win_notifications.os, "name", "nt"),
            patch.object(
                win_notifications,
                "ensure_windows_identity",
                return_value=("Obscure.IDE", "C:/tmp/obscure.png"),
            ),
            patch.object(win_notifications.subprocess, "Popen") as popen,
        ):
            ok = win_notifications.show_windows_toast(
                "  Chat   concluído \n",
                " Tarefa   pronta! \t <tag>",
                "info",
            )
            self.assertTrue(ok)
            popen.assert_called_once()
            cmd = popen.call_args.args[0]
            kwargs = popen.call_args.kwargs
            self.assertIn("-EncodedCommand", cmd)
            self.assertEqual(kwargs["creationflags"], win_notifications._CREATE_NO_WINDOW)
            self.assertEqual(kwargs["env"]["OBSCURE_TOAST_AUMID"], "Obscure.IDE")
            self.assertEqual(kwargs["env"]["OBSCURE_TOAST_TITLE"], "Chat concluído")
            self.assertEqual(kwargs["env"]["OBSCURE_TOAST_BODY"], "Tarefa pronta! <tag>")
            self.assertEqual(kwargs["env"]["OBSCURE_TOAST_ICON"], "C:/tmp/obscure.png")


if __name__ == "__main__":
    unittest.main()
