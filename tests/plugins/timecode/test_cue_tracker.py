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

import pytest


@pytest.fixture
def tracker(plugin, make_protocol):
    def create(*results):
        protocol = make_protocol(*results)
        tracker = plugin.cue_tracker.TimecodeCueTracker(
            protocol, plugin.cue_tracker.TcFormat.EBU
        )
        return tracker, protocol

    return create


def watched(cue):
    """True if the tracker is connected to the cue's time notifications."""
    return len(cue.cue_time.notify.slots) > 0


def test_track_sends_the_starting_time_then_follows_the_cue(
    plugin, tracker, call_bounded, make_cue
):
    tracker, protocol = tracker(True)
    cue = make_cue()
    cue.time = 0

    call_bounded(tracker.track, cue)

    # The first frame (time zero) is sent, and the cue is watched
    assert protocol.calls == [(plugin.cue_tracker.TcFormat.EBU, 0, -1)]
    assert tracker.cue is cue
    assert watched(cue)

    cue.cue_time.notify.emit(40)

    assert protocol.calls[-1] == (plugin.cue_tracker.TcFormat.EBU, 40, -1)
    assert tracker.cue is cue


def test_track_number_is_passed_only_when_replacing_hours(
    plugin, tracker, call_bounded, make_cue
):
    tracker, protocol = tracker(True)

    call_bounded(tracker.track, make_cue(replace_hours=True, track=3))
    call_bounded(tracker.track, make_cue(replace_hours=False, track=3))

    assert [call[2] for call in protocol.calls] == [3, -1]


def test_failed_first_send_untracks_without_connecting(
    tracker, call_bounded, make_cue
):
    tracker, protocol = tracker(False)
    cue = make_cue()

    call_bounded(tracker.track, cue)

    assert len(protocol.calls) == 1
    assert tracker.cue is None
    assert not watched(cue)

    # Nothing is left connected, notifications do not reach the protocol
    cue.cue_time.notify.emit(40)
    assert len(protocol.calls) == 1


def test_failed_notification_untracks_and_disconnects(
    tracker, call_bounded, make_cue
):
    tracker, protocol = tracker(True, False)
    cue = make_cue()

    call_bounded(tracker.track, cue)
    assert tracker.cue is cue and watched(cue)

    call_bounded(cue.cue_time.notify.emit, 40)

    assert len(protocol.calls) == 2
    assert tracker.cue is None
    assert not watched(cue)

    cue.cue_time.notify.emit(80)
    assert len(protocol.calls) == 2


def test_failure_does_not_deadlock(tracker, call_bounded, make_cue):
    """The failure handling untracks the cue while `send` holds the lock, this
    used to hang forever (bounded, so a regression cannot hang the test run)"""
    tracker, _ = tracker(False)

    call_bounded(tracker.send, 0)

    assert tracker.cue is None


def test_untrack_after_failure_is_safe(tracker, call_bounded, make_cue):
    tracker, _ = tracker(False)
    cue = make_cue()

    call_bounded(tracker.track, cue)
    call_bounded(tracker.untrack)
    call_bounded(tracker.untrack)

    assert tracker.cue is None
    assert not watched(cue)


def test_failure_of_a_stopped_cue_keeps_the_tracker_usable(
    plugin, tracker, call_bounded, make_cue
):
    """A queued notification can be delivered after the cue was untracked."""
    tracker, protocol = tracker(True)
    cue = make_cue()
    call_bounded(tracker.track, cue)
    call_bounded(tracker.untrack)
    assert tracker.cue is None and not watched(cue)

    protocol.results = [False]
    call_bounded(tracker.send, 40)

    assert tracker.cue is None

    protocol.results = [True]
    other = make_cue()
    call_bounded(tracker.track, other)

    assert tracker.cue is other
    assert watched(other)


def test_cue_replaced_after_a_failure_is_tracked_normally(
    tracker, call_bounded, make_cue
):
    tracker, _ = tracker(False, True)
    first, second = make_cue(), make_cue()

    call_bounded(tracker.track, first)
    assert tracker.cue is None

    call_bounded(tracker.track, second)

    assert tracker.cue is second
    assert watched(second)
    assert not watched(first)
