# This file is part of Linux Show Player
#
# Copyright 2026 Francesco Ceruti <ceppofrancy@gmail.com>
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

from datetime import datetime
import logging
from importlib import import_module
from pathlib import Path
import shutil

from packaging.version import InvalidVersion, Version

logger = logging.getLogger(__name__)


def run_migrations(
    package_path: str, package_name: str, from_version: str, *args
) -> bool:
    """Run the applicable migrations inside the given package.

    Migrations are python modules named `from_<version>.py` (with dots
    replaced by underscores), each exposing a `migrate(*args)` function.
    A migration is applied when its version is greater than or equal to
    `from_version` (i.e. the version the data is currently at).

    :param package_path: filesystem path of the migrations package
    :param package: dotted import name of the migrations package
    :param from_version: version the data is migrating from
    :param args: arguments passed through to each `migrate` function

    :return: True if at least one migration was executed
    """
    migrations = [
        path.stem
        for path in Path(package_path).glob("*.py")
        if path.is_file() and path.stem != "__init__"
    ]

    if len(migrations) <= 0:
        return False

    # Add a "start" migration, then sort the list and slice out the
    # migrations that must actually be applied.
    start_migration = f"from_{from_version.replace('.', '_')}"
    migrations.append(start_migration)
    migrations.sort(key=_migrations_sort_key)
    migrations = migrations[migrations.index(start_migration) + 1 :]

    for name in migrations:
        module_path = f"{package_name}.{name}"
        module = import_module(module_path)

        if hasattr(module, "migrate"):
            logger.debug(f"Running migration: {module_path}")
            module.migrate(*args)
        else:
            logger.warning(f"Invalid migration: {module_path}")

    return len(migrations) > 0


def _migrations_sort_key(version: str) -> Version:
    return Version(version.replace("from_", "").replace("_", "."))


def reset_version_dir(src: str):
    src_dir = Path(src)
    if not src_dir.is_dir():
        return

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_name = src_dir.parent / f"{src_dir.name}-{timestamp}"

    archive_path = shutil.make_archive(str(backup_name), "zip", src_dir)

    shutil.rmtree(src_dir)
    src_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Configuration backed up to: %s", archive_path)


def forward_version_dir(destination: str) -> str | None:
    destination_dir = Path(destination)
    parent_dir = destination_dir.parent

    # Destination must be a valid version
    try:
        current_version = Version(destination_dir.name)
    except InvalidVersion:
        return None

    if not parent_dir.is_dir():
        return None

    # Migrate only into a missing/empty current directory
    if destination_dir.is_dir() and any(destination_dir.iterdir()):
        return None

    older = []
    for entry in parent_dir.iterdir():
        if not entry.is_dir():
            continue

        try:
            version = Version(entry.name)
        except InvalidVersion:
            continue

        if version < current_version:
            older.append((version, entry))

    if not older:
        return None

    older.sort(key=lambda item: item[0])
    target = older[-1][1]

    shutil.copytree(target, destination_dir, dirs_exist_ok=True)
    logger.info(
        "User directory copied from version %s to %s",
        target.name,
        destination_dir.name,
    )

    return target.name
