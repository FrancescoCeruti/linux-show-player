# This file is part of Linux Show Player
#
# Copyright 2017 Francesco Ceruti <ceppofrancy@gmail.com>
#
# Linux Show Player is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# Linux Show Player is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with Linux Show Player.  If not, see <http://www.gnu.org/licenses/>.

import inspect
import logging
import os
from collections.abc import Collection
from pathlib import Path

from packaging.version import parse as version_parse

from lisp.core.collections.dotdict import DotDict
from lisp.core.has_properties import HasInstanceProperties, Property
from lisp.core.migrations import run_migrations
from lisp.core.signal import Signal
from lisp.core.util import typename

logger = logging.getLogger(__name__)


class Session(HasInstanceProperties):
    layout_type = Property(default="")
    layout = Property(default={})

    session_file = Property(default="")
    """The current session-file path, must be absolute."""

    def __init__(self, layout):
        super().__init__()
        self.finalized = Signal()

        self.layout_type = typename(layout)
        self.layout = layout

        self.cue_model = layout.cue_model

    def name(self):
        """Return the name of session, depending on the session-file."""
        if self.session_file:
            return os.path.splitext(os.path.basename(self.session_file))[0]
        else:
            return "Untitled"

    def dir(self):
        """Return the current session-file path."""
        if self.session_file:
            return os.path.dirname(self.session_file)
        else:
            return os.path.expanduser("~")

    def abs_path(self, rel_path):
        """Return an absolute version of the given path."""
        if not os.path.isabs(rel_path):
            return os.path.normpath(os.path.join(self.dir(), rel_path))

        return rel_path

    def rel_path(self, abs_path):
        """Return a relative (to the session-file) version of the given path."""
        return os.path.relpath(abs_path, start=self.dir())

    def finalize(self):
        self.layout.finalize()
        self.cue_model.reset()

        self.finalized.emit()


class SessionMigrator:
    def __init__(
        self, app_version: str, app_dir: str | Path, plugins: Collection
    ):
        self.app_version = app_version
        self.app_dir = Path(app_dir)
        self.plugins = plugins

    def migrate(self, session_path: str, session: dict) -> bool:
        has_run_migrations = False
        session = DotDict(session)
        session_app_version = session.get("meta.version", None)
        session_plugins_versions = session.get("meta.plugins", {})

        if session_app_version is None:
            session_app_version = self.guess_missing_version(session)
            session_plugins_versions = {
                name: session_app_version for name, _ in self.plugins
            }

        if version_parse(self.app_version) > version_parse(session_app_version):
            logger.debug(
                f"Version mismatch for application: found {session_app_version} - current {self.app_version}"
            )
            has_run_migrations |= run_migrations(
                self.app_dir.joinpath("migrations", "session"),
                "lisp.migrations.session",
                session_app_version,
                session_path,
                session,
            )

        for name, plugin in self.plugins:
            session_plugin_version = session_plugins_versions.get(name, None)

            if session_plugin_version is None:
                continue

            if version_parse(plugin.Version) <= version_parse(
                session_plugin_version
            ):
                continue

            module = inspect.getmodule(plugin)
            plugin_dir = Path(inspect.getfile(module)).parent

            logger.debug(
                f"Version mismatch for plugin {name}: found {session_plugin_version} - current {plugin.Version}"
            )
            has_run_migrations |= run_migrations(
                plugin_dir.joinpath("migrations", "session"),
                f"{module.__package__}.migrations.session",
                session_plugin_version,
                session_path,
                session,
            )

        return has_run_migrations

    @staticmethod
    def guess_missing_version(session_dict: DotDict) -> str:
        if "session" in session_dict:
            return "0.6.0"

        return "0.5.0"
