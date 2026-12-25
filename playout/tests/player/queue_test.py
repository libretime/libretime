from datetime import datetime, timedelta
from queue import Queue
from threading import Event
from time import sleep, time
from unittest.mock import MagicMock, patch

from libretime_playout.player.events import ActionEvent, EventKind
from libretime_playout.player.queue import PypoLiqQueue


def test_queue_thread():
    PypoLiqQueue(Queue(), MagicMock())


def test_pending_kick_survives_schedule_refresh():
    """A future kick_out missing from a schedule refresh must not be dropped
    (live show rows already past, instance still ends later - #3253)."""
    played = Event()

    liq = MagicMock()
    liq.play.side_effect = lambda item: (
        played.set() if getattr(item, "event_type", "") == "kick_out" else None
    )

    now = datetime.utcnow()
    kick = ActionEvent(
        type=EventKind.ACTION,
        event_type="kick_out",
        start=now + timedelta(seconds=3),
        end=now + timedelta(seconds=3),
    )

    queue = Queue()
    queue.put({"kick1": kick})
    PypoLiqQueue(queue, liq).start()

    sleep(0.7)  # let the first schedule land in the deque
    queue.put({})  # refresh WITHOUT the kick - the bug scenario

    assert played.wait(8), "kick_out was dropped by the refresh and never played"


def test_past_due_kick_fired_immediately_on_refresh():
    """A kick_out that became due at the exact moment a schedule refresh
    arrives must be fired immediately, not silently dropped by the
    item.start > now guard (#3254).

    Uses a time mock so the refresh processing sees kick_out as past-due
    without relying on real-time races.
    """
    played = Event()

    liq = MagicMock()
    liq.play.side_effect = lambda item: (
        played.set() if getattr(item, "event_type", "") == "kick_out" else None
    )

    real_now = datetime.utcnow()
    kick_start = real_now + timedelta(seconds=10)
    kick = ActionEvent(
        type=EventKind.ACTION,
        event_type="kick_out",
        start=kick_start,
        end=kick_start,
    )

    q = Queue()
    q.put({"kick1": kick})
    PypoLiqQueue(q, liq).start()
    sleep(0.3)  # let first schedule land in the deque; thread now waits ~10 s

    # Advance mocked time past kick_start so the refresh sees it as past-due.
    with patch("libretime_playout.player.queue.datetime") as mock_dt:
        mock_dt.utcnow.return_value = kick_start + timedelta(seconds=1)
        q.put({})  # refresh WITHOUT the kick - kick is now past-due
        assert played.wait(3), "past-due kick_out was silently dropped by the refresh"


def test_pending_kick_deduplicated_when_refresh_has_it():
    """When the refresh regenerates the same kick (active-instance query),
    the preserved copy must not double it."""
    played: list = []

    liq = MagicMock()
    liq.play.side_effect = lambda item: played.append(item)

    now = datetime.utcnow()
    start = now + timedelta(seconds=3)
    kick = ActionEvent(
        type=EventKind.ACTION, event_type="kick_out", start=start, end=start
    )

    queue = Queue()
    queue.put({"kick1": kick})
    PypoLiqQueue(queue, liq).start()

    sleep(0.7)
    queue.put({"kick1": kick})  # refresh WITH the same kick

    deadline = time() + 8
    while time() < deadline and len(played) < 1:
        sleep(0.2)
    sleep(1.5)  # grace window for a hypothetical duplicate
    assert len([p for p in played if getattr(p, "event_type", "") == "kick_out"]) == 1
