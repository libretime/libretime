from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

from dateutil.tz import tzutc

from libretime_playout.player.events import EventKind, FileEvent
from libretime_playout.player.liquidsoap import (
    Liquidsoap,
    TelnetLiquidsoap,
    create_liquidsoap_annotation,
)


@patch("libretime_playout.player.events.CACHE_DIR", Path("/fake"))
def test_create_liquidsoap_annotation():
    file_event = FileEvent(
        type=EventKind.FILE,
        row_id=1,
        start=datetime(2022, 9, 5, 11, tzinfo=tzutc()),
        end=datetime(2022, 9, 5, 11, 5, 2, tzinfo=tzutc()),
        uri=None,
        id=2,
        show_name="Show 1",
        fade_in=500.0,
        fade_out=500.0,
        cue_in=13.7008,
        cue_out=315.845,
        track_title='My Friend the "Forest"',
        artist_name="Nils Frahm",
        mime="audio/flac",
        replay_gain=11.46,
        filesize=10000,
    )

    assert create_liquidsoap_annotation(file_event) == (
        "annotate:"
        'media_id="2",'
        'schedule_table_id="1",'
        'liq_start_next="0",'
        'liq_fade_in="0.5",'
        'liq_fade_out="0.5",'
        'liq_cue_in="13.7008",'
        'liq_cue_out="315.845",'
        'replay_gain="11.46 dB",'
        'artist="Nils Frahm",'
        'title="My Friend the \\"Forest\\""'
        ":/fake/2.flac"
    )

    file_event.artist_name = "New\nline to space"
    file_event.track_title = "Trailing\nnewline\n"

    assert create_liquidsoap_annotation(file_event) == (
        "annotate:"
        'media_id="2",'
        'schedule_table_id="1",'
        'liq_start_next="0",'
        'liq_fade_in="0.5",'
        'liq_fade_out="0.5",'
        'liq_cue_in="13.7008",'
        'liq_cue_out="315.845",'
        'replay_gain="11.46 dB",'
        'artist="New line to space",'
        'title="Trailing newline"'
        ":/fake/2.flac"
    )


def test_liquidsoap():
    Liquidsoap(MagicMock())


def test_disconnect_source_kicks_harbor_too():
    """Flipping the switch flag off leaves the DJ's TCP session open
    (#3253): disconnect_source must also send the harbor stop."""
    liq_client = MagicMock()
    telnet = TelnetLiquidsoap(liq_client, MagicMock())

    telnet.disconnect_source("live_dj")

    liq_client.source_switch_status.assert_called_once_with("live_dj", False)
    liq_client.harbor_kick.assert_called_once_with("live_dj")


def test_switch_source_kicks_harbor_when_dj_turned_off():
    """Turning a DJ source off via switch_source must also kick the harbor
    so the encoder disconnects at show end even if the kick_out ActionEvent
    was dropped by a concurrent update_schedule message."""
    for sourcename in ("live_dj", "master_dj"):
        liq_client = MagicMock()
        telnet = TelnetLiquidsoap(liq_client, MagicMock())

        telnet.switch_source(sourcename, "off")

        liq_client.source_switch_status.assert_called_once_with(sourcename, False)
        liq_client.harbor_kick.assert_called_once_with(sourcename)


def test_switch_source_does_not_kick_harbor_when_turned_on():
    """Turning a source on must never trigger a harbor kick."""
    liq_client = MagicMock()
    telnet = TelnetLiquidsoap(liq_client, MagicMock())

    telnet.switch_source("live_dj", "on")

    liq_client.harbor_kick.assert_not_called()


def test_switch_source_does_not_kick_harbor_for_scheduled_play():
    """scheduled_play is not a harbor input; switching it off must not kick."""
    liq_client = MagicMock()
    telnet = TelnetLiquidsoap(liq_client, MagicMock())

    telnet.switch_source("scheduled_play", "off")

    liq_client.harbor_kick.assert_not_called()


def test_switch_source_swallows_harbor_kick_oserror():
    """An OSError from harbor_kick during switch_source must not propagate
    so a missing or unreachable harbor does not break scheduling."""
    liq_client = MagicMock()
    liq_client.harbor_kick.side_effect = OSError("connection refused")
    telnet = TelnetLiquidsoap(liq_client, MagicMock())

    telnet.switch_source("live_dj", "off")  # must not raise

    liq_client.harbor_kick.assert_called_once_with("live_dj")
