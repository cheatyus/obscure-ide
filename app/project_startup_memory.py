"""Bounded app-owned startup preferences; never save project paths or commands."""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
import re

from workspaces import read_json, write_json


_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_LIMIT = 24


def _key(path):
    # A distinguishable absolute project identity without recording its path.
    return sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest()


class ProjectStartupMemory:
    def __init__(self, settings):
        self.settings = settings
        self.path = Path(settings.directory) / "project-startup.json"

    def _read(self):
        try:
            parsed = read_json(self.path, limit=16 * 1024)
            if not isinstance(parsed, dict):
                return {}
            return {key: row for key, row in list(parsed.items())[-_LIMIT:]
                    if _DIGEST.fullmatch(key) and isinstance(row, list) and len(row) == 3
                    and all(isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable()
                            for value in row)
                    and _DIGEST.fullmatch(row[0])}
        except (OSError, ValueError, RuntimeError):
            return {}

    def for_target(self, source, project):
        memory = self._read().get(_key(source))
        return tuple(memory[1:]) if memory and memory[0] == _key(project) else None

    def remember(self, source, project, configuration, platform):
        if not all(isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable()
                   for value in (configuration, platform)):
            return
        try:
            with self.settings._write_lock():
                data = self._read()
                source_key = _key(source)
                data.pop(source_key, None)
                data[source_key] = [_key(project), configuration, platform]
                write_json(self.path, dict(list(data.items())[-_LIMIT:]), private=True)
        except (OSError, ValueError, RuntimeError):
            # Failure to persist an optional preference must not stop the app.
            pass
