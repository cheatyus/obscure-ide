"""Localize only Obscure-owned native messages, independent of user/OS output."""
from __future__ import annotations

from host_labels import LABELS

DEFAULT_LOCALE = "pt-BR"
_COLUMNS = {"en": 0, "fr": 1, "it": 2, "ru": 3}
QUIT_CONFIRMATION = "Existem alterações não salvas. Deseja sair sem salvá-las?"


def normalize_locale(value):
    return value if isinstance(value, str) and value in _COLUMNS else DEFAULT_LOCALE


def profile_locale(store):
    try:
        return normalize_locale(store["profiles"][store["activeProfile"]]["settings"].get("locale"))
    except (AttributeError, KeyError, TypeError):
        return DEFAULT_LOCALE


def translate(locale, source, **values):
    column = _COLUMNS.get(normalize_locale(locale))
    row = LABELS.get(source)
    template = row[column] if row is not None and column is not None else source
    # Only named parameters supplied by the caller are substituted. Their content
    # (paths, filenames, inputs) is inserted once and is never treated as a template.
    return template.format_map(values) if values else template


class LocalizedValueError(ValueError):
    """Error with typed arguments, preserving the Portuguese fallback for source users."""

    def __init__(self, source, **values):
        self.source = source
        self.values = values
        super().__init__(translate(DEFAULT_LOCALE, source, **values))


def error_text(locale, error):
    if isinstance(error, LocalizedValueError):
        return translate(locale, error.source, **error.values)
    # Unknown OS-, dependency- and process-originated strings pass through unchanged.
    return translate(locale, str(error))


def for_dialog(dialogs, source, **values):
    return translate(getattr(dialogs, "locale", DEFAULT_LOCALE), source, **values)


def confirm(dialogs, title, body, *, suffix="", **values):
    return dialogs.confirm(for_dialog(dialogs, title), for_dialog(dialogs, body, **values) + suffix)
