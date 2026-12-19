"""Reserve fresh, app-owned build directories without overwriting user files."""
from __future__ import annotations

from itertools import islice
from pathlib import Path
import shutil
import tempfile

from host_locale import LocalizedValueError
from workspace import in_workspace


MAX_STANDALONE_BUILDS = 48


def reserve_build_directory(settings):
    # The app initializes its local settings directory before a run action is
    # available. Never follow a symlink/reparse point into a different folder.
    if not isinstance(settings, Path) or not settings.is_absolute() or not in_workspace(settings, settings):
        raise LocalizedValueError("A pasta de builds do Obscure não está disponível.")
    builds = settings / "Builds"
    builds.mkdir(exist_ok=True)
    if not builds.is_dir() or not in_workspace(builds, settings):
        raise LocalizedValueError("A pasta de builds do Obscure não está disponível.")
    if len(list(islice(builds.glob("build-*"), MAX_STANDALONE_BUILDS))) == MAX_STANDALONE_BUILDS:
        raise LocalizedValueError("A pasta de builds atingiu o limite. Remova resultados antigos em {path}.",
                                  path=str(builds))
    return Path(tempfile.mkdtemp(prefix="build-", dir=builds))


def remove_failed_build(path):
    # Called only with a unique directory created by reserve_build_directory.
    # shutil.rmtree does not follow directory links in the build outputs.
    shutil.rmtree(path, ignore_errors=True)
