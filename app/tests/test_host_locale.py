from __future__ import annotations

import ast
from pathlib import Path
from string import Formatter
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bridge import NativeFiles
from host_labels import LABELS
from host_locale import QUIT_CONFIRMATION, LocalizedValueError, confirm, error_text, translate
from main import ChromeApi, Dialogs, main
from preferences import Preferences


class Picker:
    def __init__(self):
        self.localization = {}
        self.calls = []

    def create_confirmation_dialog(self, title, body):
        self.calls.append((title, body))
        return False

    def create_file_dialog(self, kind, **options):
        self.calls.append((kind, options))
        return None


def source_fields(template):
    return sorted(name for _, name, _, _ in Formatter().parse(template) if name is not None)


class LocaleTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.dialogs = Dialogs(SimpleNamespace(FileDialog=SimpleNamespace(OPEN=1)))
        native = NativeFiles(self.dialogs, self.root / "prefs")
        self.api = ChromeApi(native, lambda: True)
        self.addCleanup(self.api._close_services)
        self.dialogs.window = Picker()

    def change_locale(self, locale):
        preferences = self.api.load_preferences()["data"]
        preferences["profiles"][preferences["activeProfile"]]["settings"]["locale"] = locale
        reply = self.api.save_preferences(preferences, preferences["revision"])
        self.assertTrue(reply["ok"], reply)
        self.assertEqual(self.dialogs.locale, locale)

    def test_host_errors_and_close_message_update_in_all_languages(self):
        error = {
            "pt-BR": "Identificador de arquivo ou pasta inválido.",
            "en": "Invalid file or folder identifier.",
            "fr": "Identifiant de fichier ou de dossier non valide.",
            "it": "Identificatore di file o cartella non valido.",
            "ru": "Недопустимый идентификатор файла или папки.",
        }
        for locale, expected in error.items():
            with self.subTest(locale=locale):
                self.change_locale(locale)
                reply = self.api.read_file("fixture-opaque-id")
                self.assertEqual(reply, {"ok": False, "error": expected})
                self.assertEqual(self.dialogs.window.localization["global.quitConfirmation"],
                                 translate(locale, QUIT_CONFIRMATION))

    def test_startup_honors_active_profile_then_does_not_change_after_failed_save(self):
        self.change_locale("ru")
        dialogs = Dialogs(self.dialogs.webview)
        api = ChromeApi(NativeFiles(dialogs, self.root / "prefs"), lambda: True)
        self.addCleanup(api._close_services)
        self.assertEqual(dialogs.locale, "ru")
        self.assertIn("сохран", dialogs.localization()["global.quitConfirmation"])
        data = api.load_preferences()["data"]
        data["profiles"][data["activeProfile"]]["settings"]["locale"] = "fr"
        self.assertFalse(api.save_preferences(data, 0)["ok"])
        self.assertEqual(dialogs.locale, "ru")

    def test_native_messages_preserve_paths_and_user_input_verbatim(self):
        self.change_locale("fr")
        source = self.root / "Сохранить {untouched}.py"
        source.write_text("print('synthetic fixture')", encoding="utf-8")
        token = self.api._native.grant(source)["id"]
        with patch.object(self.api._sessions, "start_prepared_file") as start, \
                patch.object(self.api._sessions, "_resolve_executable", return_value=self.root / "python.exe"):
            self.assertEqual(self.api.session_run_file("python", token), {"ok": True, "data": None})
            self.assertFalse(start.called)
        self.assertEqual(
            self.dialogs.window.calls[-1],
            ("Exécuter le fichier", f"Exécuter la version enregistrée de {source.name} avec Python ?"),
        )
        selected = "echo {selection} · café"
        confirm(self.dialogs, "Executar seleção", "Enviar esta seleção ao terminal ativo?",
                suffix="\n\n" + selected)
        self.assertEqual(self.dialogs.window.calls[-1][1].split("\n\n", 1)[1], selected)
        self.assertFalse(self.api._native.workspaces.approve_import([source.parent]))
        self.assertTrue(self.dialogs.window.calls[-1][1].endswith("\n\n" + str(source.parent)))

    def test_dialog_filters_preserve_exact_extension_patterns(self):
        self.change_locale("it")
        self.assertEqual(self.dialogs.pick_plugins(), ())
        self.assertEqual(self.dialogs.window.calls[-1][1]["file_types"],
            ("Estensioni (*.vsix;*.obscure-plugin;*.json)", "Tutti i file (*.*)"))
        self.api._native.workspaces.open_dialog()
        self.assertEqual(self.dialogs.window.calls[-1][1]["file_types"],
            ("Area di lavoro Obscure (*.obscure-workspace)",))

    def test_app_diagnostics_translate_but_standard_parser_messages_are_untouched(self):
        self.change_locale("en")
        result = self.api.diagnose_text("JSON", '{"odd{token}": 1, "odd{token}": 2}')["data"]
        self.assertEqual(result[0]["message"], "Duplicate JSON key: 'odd{token}'")
        self.assertIn("not allowed", self.api.diagnose_text("JSON", '{"num":NaN}')["data"][0]["message"])
        broken = '{"x": ??}'
        baseline = self.api.diagnose_text("JSON", broken)["data"]
        self.change_locale("fr")
        self.assertEqual(self.api.diagnose_text("JSON", broken)["data"], baseline)

    def test_host_cli_help_uses_stored_profile_locale(self):
        self.change_locale("fr")
        with patch("main.preferences_dir", return_value=self.root / "prefs"), patch("sys.stdout") as stdout:
            with self.assertRaises(SystemExit) as code:
                main(["--help"])
        self.assertEqual(code.exception.code, 0)
        output = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn("profil de terminal", output)

    def test_unknown_and_os_diagnostics_remain_unchanged(self):
        native = OSError(5, "Custom OS message {0}", "fichier.json")
        self.assertEqual(error_text("ru", native), str(native))
        self.assertEqual(translate(["en"], "Extensões"), "Extensões")
        err = LocalizedValueError("Valor inválido para {key}.", key="{name}")
        self.assertEqual(error_text("en", err), "Invalid value for {name}.")
        self.assertEqual(str(err), "Valor inválido para {name}.")

    def test_catalog_parity_and_coverage(self):
        root = Path(__file__).resolve().parents[1]
        data = ast.parse((root / "host_labels.py").read_text(encoding="utf-8"))
        rows = next(statement.value for statement in data.body if isinstance(statement, ast.Assign))
        self.assertEqual(len(rows.keys), len(LABELS), "duplicate key in native label catalog")
        for source, row in LABELS.items():
            self.assertEqual(len(row), 4, source)
            for value in row:
                self.assertTrue(value.strip(), source)
                self.assertEqual(source_fields(value), source_fields(source), source)
        for module in sorted(root.glob("*.py")):
            tree = ast.parse(module.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call)
                    or not isinstance(node.exc.func, ast.Name) or not node.exc.args
                    or node.exc.func.id not in {"OSError", "RuntimeError", "ValueError", "LocalizedValueError"}):
                    continue
                message = node.exc.args[0]
                if isinstance(message, ast.Constant) and isinstance(message.value, str):
                    self.assertIn(message.value, LABELS, f"{module.name}:{node.lineno}")


if __name__ == "__main__":
    unittest.main()
