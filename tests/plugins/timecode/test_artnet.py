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

import struct
from types import SimpleNamespace

import pytest

EBU_CODE = 0x01


class FakeUdp:
    """Replaces the `socket` module used by the Art-Net sender."""

    def __init__(self):
        self.sent = []
        self.error = None

        udp = self

        class Socket:
            def __init__(self, *args):
                pass

            def setsockopt(self, *args):
                pass

            def sendto(self, packet, address):
                if udp.error is not None:
                    raise udp.error
                udp.sent.append((bytes(packet), address))

            def close(self):
                pass

        self.module = SimpleNamespace(
            AF_INET=2,
            SOCK_DGRAM=2,
            SOL_SOCKET=1,
            SO_BROADCAST=6,
            socket=Socket,
        )

    def decoded(self):
        """(hours, minutes, seconds, frames, type) of every packet sent."""
        result = []
        for packet, _ in self.sent:
            assert packet[:8] == b"Art-Net\x00"
            assert packet[8:10] == struct.pack("<H", 0x9700)
            frames, seconds, minutes, hours, kind = packet[14:19]
            result.append((hours, minutes, seconds, frames, kind))

        return result


@pytest.fixture
def udp(plugin, monkeypatch):
    udp = FakeUdp()
    monkeypatch.setattr(plugin.artnet, "socket", udp.module)

    return udp


@pytest.fixture
def ebu(plugin):
    return plugin.cue_tracker.TcFormat.EBU


def test_every_update_is_sent_including_a_replay(plugin, udp, ebu):
    artnet = plugin.artnet.Artnet()

    # The first frame (time zero), a seek/replay going backward, ...
    for time in (0, 40, 10_000, 0, 40):
        assert artnet.send(ebu, time) is True

    assert udp.decoded() == [
        (0, 0, 0, 0, EBU_CODE),
        (0, 0, 0, 1, EBU_CODE),
        (0, 0, 10, 0, EBU_CODE),
        (0, 0, 0, 0, EBU_CODE),
        (0, 0, 0, 1, EBU_CODE),
    ]


def test_ebu_frame_numbering_and_the_static_hours_override(plugin, udp, ebu):
    artnet = plugin.artnet.Artnet()

    # 39ms is still the first frame, 40ms is the second one at 25 fps
    artnet.send(ebu, 39)
    artnet.send(ebu, 40)
    # 1:01:01 and 80ms, the third frame
    artnet.send(ebu, 3_661_080)
    # The track number replaces the hours, 0 is a valid track number
    artnet.send(ebu, 5_080, track=7)
    artnet.send(ebu, 3_661_080, track=0)

    assert udp.decoded() == [
        (0, 0, 0, 0, EBU_CODE),
        (0, 0, 0, 1, EBU_CODE),
        (1, 1, 1, 2, EBU_CODE),
        (7, 0, 5, 2, EBU_CODE),
        (0, 1, 1, 2, EBU_CODE),
    ]


def test_send_failure_is_reported(plugin, udp, ebu):
    artnet = plugin.artnet.Artnet()
    udp.error = OSError("Network is unreachable")

    assert artnet.send(ebu, 0) is False
    assert udp.sent == []

    # Once the problem is gone, sending works again
    udp.error = None
    assert artnet.send(ebu, 0) is True
    assert len(udp.sent) == 1
