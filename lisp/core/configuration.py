# This file is part of Linux Show Player
#
# Copyright 2018 Francesco Ceruti <ceppofrancy@gmail.com>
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

from copy import deepcopy
import json
import logging
from abc import ABCMeta, abstractmethod
from os import path
from pathlib import Path

from packaging.version import Version

from lisp.core.collections.dotdict import _UNSET, DotDict, PathError
from lisp.core.migrations import run_migrations
from lisp.core.signal import Signal
from lisp.core.util import dict_merge_diff
from lisp.ui.ui_utils import translate

logger = logging.getLogger(__name__)


class Configuration(DotDict, metaclass=ABCMeta):
    """ABC for configuration objects.

    Subclasses need to implement `read` and `write` methods.
    """

    def __init__(self, root=None):
        super().__init__(root=root)
        self.changed = Signal()
        self.updated = Signal()

    @abstractmethod
    def read(self):
        pass

    @abstractmethod
    def write(self):
        pass

    def get(self, key: str, default=_UNSET):
        try:
            return super().get(key)
        except PathError as e:
            if default is _UNSET:
                raise e

            logger.info(
                translate(
                    "ConfigurationInfo",
                    'Invalid path "{}", return default.',
                ).format(key)
            )

            return default

    def set(self, key: str, value):
        changed = super().set(key, value)
        if changed:
            self.changed.emit(key, value)

        return changed

    def update(self, other: dict) -> bool:
        if diff := dict_merge_diff(self._root, other):
            super().update(diff)
            self.updated.emit(diff)

            return True

        return False


class DummyConfiguration(Configuration):
    """Configuration without read/write capabilities."""

    def read(self):
        pass

    def write(self):
        pass


class MigrationRunner:
    """A set of versioned content migrations for a package.

    Bundles the migrations package, its filesystem path, and the version the
    data is migrating from, so callers pass a single object around.
    """

    def __init__(
        self, package_path: str, package_name: str, target_version: str
    ):
        self.package_path = package_path
        self.package_name = package_name
        self.target_version = target_version

    def migrate(self, from_version: str, to_migrate: dict) -> bool:
        target_version_obj = Version(self.target_version)
        from_version_obj = Version(from_version)

        if target_version_obj == from_version_obj:
            return False

        if target_version_obj < from_version_obj:
            raise ValueError("Configuration downgrade is not supported.")

        return run_migrations(
            self.package_path,
            self.package_name,
            from_version,
            DotDict(to_migrate),
        )


class JSONFileConfiguration(Configuration):
    """Read/Write configurations from/to a JSON file.

    Two paths must be provided on creation: the user-path is used to read and
    write the configuration, while the default-path holds the built-in
    defaults.

    On every read the user configuration is merged over the defaults (the user
    takes precedence). Migrations (`from_X`modules inside `migrations_package`)
    are run over the user configuration before merging when `from_version` is set.

    While the default-path can (and should) be read-only, the user-path must
    be writable by the application.
    """

    def __init__(
        self,
        user_path: str,
        default_path: str,
        migrations: MigrationRunner,
        read: bool = True,
    ):
        super().__init__()

        self.user_path = user_path
        self.default_path = default_path
        self.migrations = migrations

        if read:
            self.read()

    def read(self):
        defaults = self._read_json(self.default_path)
        user = self._read_json(self.user_path)

        logger.debug(
            translate(
                "ConfigurationDebug", "Configuration read from {}"
            ).format(self.user_path)
        )

        migrated = self._migrate(user)

        # Merge the user configuration over the defaults (user wins).
        self._root = defaults
        self.update(migrated)

        # Write the effective config when needed
        if dict_merge_diff(user, self._root):
            self.write()

    def write(self):
        with open(self.user_path, "w") as f:
            json.dump(self._root, f, indent=True)

        logger.debug(
            translate(
                "ConfigurationDebug", "Configuration written at {}"
            ).format(self.user_path)
        )

    def _migrate(self, to_migrate: dict) -> dict:
        if not to_migrate:
            return {"__version__": self.migrations.target_version}

        migrated = deepcopy(to_migrate)
        migrated.pop("_version_", None)

        # Run content migrations on the user configuration, and sync the version.
        # If the migration fails, we discard the user config
        from_version = migrated.get("__version__", "0")
        try:
            self.migrations.migrate(from_version, migrated)
            migrated["__version__"] = self.migrations.target_version

            return migrated
        except Exception:
            logger.exception(
                translate(
                    "ConfigurationError",
                    "Cannot migrate configuration from {}. Default values will be used instead.",
                ).format(self.user_path)
            )
            self._backup_user_file(from_version)

            return {"__version__": self.migrations.target_version}

    def _backup_user_file(self, version: str):
        user_file = Path(self.user_path)
        if not user_file.exists():
            return None

        version = version.replace("/", "_").replace("\\", "_")
        backup_file = user_file.with_suffix(f".{version}.json.bak")
        counter = 1
        while backup_file.exists():
            backup_file = user_file.with_suffix(
                f".{version}_{counter}.json.bak"
            )
            counter += 1

        user_file.replace(backup_file)

        logger.info(
            translate(
                "ConfigurationInfo",
                "Previous configuration backed up at {}",
            ).format(str(backup_file))
        )

    @staticmethod
    def _read_json(file_path) -> dict:
        if not path.exists(file_path):
            return {}

        with open(file_path, "r") as f:
            if isinstance(content := json.load(f), dict):
                return content

        return {}
