# This file is part of Linux Show Player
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

"""Test harness for the timecode plugin.

The real `cue_tracker` and `artnet` modules are loaded from the source tree,
without Qt, a QApplication or the rest of LiSP: the packages are replaced with
empty shells (so no `__init__.py` is executed) and the few Qt-dependent
modules are replaced with minimal fakes.
"""

import sys
import threading
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]

PACKAGES = (
    "lisp",
    "lisp.core",
    "lisp.cues",
    "lisp.ui",
    "lisp.plugins",
    "lisp.plugins.timecode",
    "lisp.plugins.timecode.protocols",
)


class FakeConnection:
    Direct = "Direct"
    QtQueued = "QtQueued"


class FakeSignal:
    """Mimics `lisp.core.signal.Signal`: slots are connected only once, and
    disconnecting a slot that is not connected does nothing."""

    def __init__(self):
        self.slots = {}

    @staticmethod
    def _id(slot):
        return id(getattr(slot, "__func__", slot)), id(
            getattr(slot, "__self__", None)
        )

    def connect(self, slot, mode=FakeConnection.Direct):
        self.slots.setdefault(self._id(slot), (slot, mode))

    def disconnect(self, slot=None):
        if slot is None:
            self.slots.clear()
        else:
            self.slots.pop(self._id(slot), None)

    def emit(self, *args):
        for slot, _ in list(self.slots.values()):
            slot(*args)


class FakeCueTime:
    """Like `CueTime`, one instance for each cue (this is also what makes a
    leaked connection survive until the cue is tracked again)."""

    _Clock = None

    def __new__(cls, cue):
        if getattr(cue, "cue_time", None) is None:
            cue.cue_time = super().__new__(cls)
            cue.cue_time.notify = FakeSignal()
        return cue.cue_time

    def __init__(self, cue):
        pass


class FakeCue:
    def __init__(self, replace_hours=False, track=0):
        self.timecode = {
            "enabled": True,
            "replace_hours": replace_hours,
            "track": track,
        }
        self.time = 0
        self.cue_time = None

    def current_time(self):
        return self.time


def _module(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


def _package(name):
    package = types.ModuleType(name)
    package.__path__ = [str(ROOT.joinpath(*name.split(".")))]
    return package


def _is_stubbed(name):
    return name == "lisp" or name.startswith("lisp.")


@pytest.fixture(scope="session")
def plugin():
    """The timecode plugin modules, loaded without any Qt dependency."""
    import importlib

    saved = {k: v for k, v in sys.modules.items() if _is_stubbed(k)}
    for name in saved:
        del sys.modules[name]

    try:
        for name in PACKAGES:
            sys.modules[name] = _package(name)

        sys.modules["lisp.core.clock"] = _module(
            "lisp.core.clock", Clock=lambda timeout: None
        )
        sys.modules["lisp.core.signal"] = _module(
            "lisp.core.signal", Signal=FakeSignal, Connection=FakeConnection
        )
        sys.modules["lisp.cues.cue_time"] = _module(
            "lisp.cues.cue_time", CueTime=FakeCueTime
        )
        sys.modules["lisp.ui.ui_utils"] = _module(
            "lisp.ui.ui_utils",
            translate=lambda context, text, *args, **kwargs: text,
        )

        yield SimpleNamespace(
            cue_tracker=importlib.import_module(
                "lisp.plugins.timecode.cue_tracker"
            ),
            protocol=importlib.import_module("lisp.plugins.timecode.protocol"),
            artnet=importlib.import_module(
                "lisp.plugins.timecode.protocols.artnet"
            ),
        )
    finally:
        for name in [k for k in sys.modules if _is_stubbed(k)]:
            del sys.modules[name]
        sys.modules.update(saved)


@pytest.fixture
def call_bounded():
    """Run a callable in a daemon thread and fail, instead of hanging the whole
    test run, if it does not return in time (e.g. because of a deadlock)."""

    def call(function, *args, timeout=5.0):
        outcome = {}

        def target():
            try:
                outcome["value"] = function(*args)
            except Exception as e:  # noqa: BLE001, re-raised below
                outcome["error"] = e

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        thread.join(timeout)

        if thread.is_alive():
            pytest.fail(
                f"{function.__qualname__} did not return in {timeout}s "
                "(deadlock?)",
                pytrace=False,
            )
        if "error" in outcome:
            raise outcome["error"]

        return outcome.get("value")

    return call


@pytest.fixture
def make_protocol(plugin):
    """Create fake protocols, `results` are returned in order by `send`, the
    last one is repeated."""

    class FakeProtocol(plugin.protocol.TimecodeProtocol):
        def __init__(self, *results):
            self.calls = []
            self.results = list(results) or [True]

        def send(self, fmt, time, track=-1):
            self.calls.append((fmt, time, track))
            if len(self.results) > 1:
                return self.results.pop(0)
            return self.results[0]

    return FakeProtocol


@pytest.fixture
def make_cue():
    return FakeCue
