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

import argparse
import logging
import os
import signal
import sys
from functools import partial
from logging.handlers import RotatingFileHandler

from PyQt6.QtCore import QLocale, QLibraryInfo, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from lisp import (
    app_dirs,
    __version__ as APP_VERSION,
    APP_DIR,
    DEFAULT_APP_CONFIG,
    USER_APP_CONFIG,
    plugins,
)
from lisp.application import Application
from lisp.core.configuration import JSONFileConfiguration, MigrationRunner
from lisp.core.migrations import forward_version_dir, reset_version_dir
from lisp.ui import themes
from lisp.ui.icons import IconTheme
from lisp.ui.ui_utils import install_translation, PyQtUnixSignalHandler

logger = logging.getLogger(__name__)


def main():
    # Parse the command-line arguments
    parser = argparse.ArgumentParser(
        description="Cue player for stage productions."
    )
    parser.add_argument(
        "-f",
        "--file",
        default="",
        nargs="?",
        const="",
        help="Session file to open",
    )
    parser.add_argument(
        "-l",
        "--log",
        choices=["debug", "info", "warning"],
        default="warning",
        help="Change output verbosity. default: warning",
    )
    parser.add_argument(
        "--locale", default="", help="Force specified locale/language"
    )
    parser.add_argument(
        "--reset-config",
        action="store_true",
        help="Reset the user configuration to defaults",
    )

    args = parser.parse_args()

    # Make sure the application user directories exist
    os.makedirs(app_dirs.user_config_dir, exist_ok=True)
    os.makedirs(app_dirs.user_data_dir, exist_ok=True)

    # Get logging level for the console
    if args.log == "debug":
        console_log_level = logging.DEBUG
        # If something bad happen at low-level (e.g. segfault) print the stack
        import faulthandler

        faulthandler.enable()
    elif args.log == "info":
        console_log_level = logging.INFO
    else:
        console_log_level = logging.WARNING

    # Setup the root logger
    default_formatter = logging.Formatter(
        "%(asctime)s.%(msecs)03d\t%(name)s\t%(levelname)s\t%(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)

    # Create the console handler
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(default_formatter)
    stream_handler.setLevel(console_log_level)
    root_logger.addHandler(stream_handler)

    # Make sure the logs directory exists
    os.makedirs(app_dirs.user_log_dir, exist_ok=True)
    # Create the file handler
    file_handler = RotatingFileHandler(
        os.path.join(app_dirs.user_log_dir, "lisp.log"),
        maxBytes=10 * (2**20),
        backupCount=5,
    )
    file_handler.setFormatter(default_formatter)
    root_logger.addHandler(file_handler)

    if args.reset_config:
        # Reset the user configuration
        reset_version_dir(app_dirs.user_config_dir)
    else:
        # Copy configurations from a previous version, when the current config dir is empty
        forward_version_dir(app_dirs.user_config_dir)

    # Load application configuration
    app_conf = JSONFileConfiguration(
        USER_APP_CONFIG,
        DEFAULT_APP_CONFIG,
        migrations=MigrationRunner(
            os.path.join(APP_DIR, "migrations", "config"),
            "lisp.migrations.config",
            APP_VERSION,
        ),
    )

    # Create the QApplication
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("Linux Show Player")
    qt_app.setDesktopFileName(os.environ.get("FLATPAK_ID", "linuxshowplayer"))
    qt_app.setQuitOnLastWindowClosed(True)

    # Get/Set the locale
    if args.locale:
        qt_locale = QLocale(args.locale)
    elif app_conf["locale"]:
        qt_locale = QLocale(app_conf["locale"])
    else:
        qt_locale = QLocale()

    QLocale.setDefault(qt_locale)
    logging.info(
        f'Using "{qt_locale.name()}" locale -> {qt_locale.uiLanguages()}'
    )

    # Qt platform translation
    qt_tr_path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    # install_translation("qt", tr_path=qt_tr_path)
    install_translation("qtbase", tr_path=qt_tr_path)
    # Main app translations
    install_translation("base")

    # Set UI theme
    try:
        theme_name = app_conf["theme.theme"]
        themes.get_theme(theme_name).apply(qt_app)
        logging.info(f'Using "{theme_name}" theme')
    except Exception:
        logging.exception("Unable to load theme.")

    # Set LiSP icon theme
    try:
        icon_theme = app_conf["theme.icons"]
        IconTheme.set_theme_name(icon_theme)
        logging.info(f'Using "{icon_theme}" icon theme')
    except Exception:
        logging.exception("Unable to load icon theme.")
    else:
        # Set application icon
        qt_app.setWindowIcon(
            QIcon(IconTheme.get("linux-show-player").pixmap(128, 128))
        )

    # Initialize the application
    lisp_app = Application(app_conf)
    plugins.load_plugins(lisp_app)

    # Handle SIGTERM and SIGINT by quitting the QApplication
    def handle_quit_signal(*_):
        qt_app.quit()

    signal.signal(signal.SIGTERM, handle_quit_signal)
    signal.signal(signal.SIGINT, handle_quit_signal)

    with PyQtUnixSignalHandler():
        # Defer application start when QT main-loop starts
        QTimer.singleShot(0, partial(lisp_app.start, session_file=args.file))
        # Start QT main-loop, blocks until exit
        exit_code = qt_app.exec()

        # Finalize all and exit
        plugins.finalize_plugins()
        lisp_app.finalize()

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
