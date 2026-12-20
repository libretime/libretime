from queue import Queue
from types import SimpleNamespace
from unittest.mock import MagicMock

from libretime_playout.player.file import PypoFile


def test_file_thread():
    PypoFile(
        Queue(),
        MagicMock(),
    )


def test_reported_file_size_names_the_field_the_api_has(tmp_path):
    """
    The payload playout sends when it records a show.

    The api's field is "size" ("filesize" is its column name) and a patch carrying an
    unknown key is accepted and ignored, so this asserts the key by name: a rename on
    either side has to fail here rather than leave recordings whose size is never
    stored, which is what happened when the api renamed the field.
    """
    api_client = MagicMock()
    recorded = tmp_path / "recording.mp3"
    recorded.write_bytes(b"0123456789")

    pypo_file = PypoFile(Queue(), api_client)
    size = pypo_file.report_file_size_and_md5_to_api(str(recorded), 42)

    assert size == 10

    _args, kwargs = api_client.update_file.call_args

    assert kwargs["json"] == {
        "size": 10,
        "md5": "781e5e245d69b566979b86e28d23f2c7",
    }


def _event(tmp_path, filesize):
    return SimpleNamespace(
        id=5,
        filesize=filesize,
        local_filepath=tmp_path / "5.mp3",
        file_ready=False,
    )


def _api(chunks):
    api_client = MagicMock()
    api_client.download_file.return_value.iter_content.return_value = chunks
    return api_client


def test_copy_file_rejects_truncated_download(tmp_path):
    """
    A stream cut short leaves bytes on disk that often still parse.

    The API metadata knows the real size, so an incomplete download must
    not be marked ready: it would air as a stub (and be replayed against
    the item's scheduled length) instead of being fetched again.
    """
    event = _event(tmp_path, filesize=200)
    pypo_file = PypoFile(Queue(), _api([b"x" * 100, b"x" * 40]))

    pypo_file.copy_file(event)

    assert event.file_ready is False
    assert not event.local_filepath.exists()


def test_copy_file_accepts_complete_download(tmp_path):
    event = _event(tmp_path, filesize=200)
    pypo_file = PypoFile(Queue(), _api([b"x" * 200]))

    pypo_file.copy_file(event)

    assert event.file_ready is True
    assert event.local_filepath.stat().st_size == 200


def test_copy_file_redownloads_stale_partial_cache_entry(tmp_path):
    """
    A partial file left in the cache must not survive on the size shortcut.

    Without the size comparison, an interrupted download poisons the cache
    permanently: every later attempt finds the file and declares it ready.
    """
    event = _event(tmp_path, filesize=200)
    event.local_filepath.write_bytes(b"x" * 140)
    pypo_file = PypoFile(Queue(), _api([b"y" * 200]))

    pypo_file.copy_file(event)

    assert event.file_ready is True
    assert event.local_filepath.read_bytes() == b"y" * 200


def test_copy_file_uses_complete_cache_entry_without_downloading(tmp_path):
    """
    The healthy fast path: a cached file of exactly the expected size is
    played as-is, and the API download is never touched.
    """
    event = _event(tmp_path, filesize=200)
    event.local_filepath.write_bytes(b"c" * 200)
    api_client = _api([b"y" * 200])

    PypoFile(Queue(), api_client).copy_file(event)

    assert event.file_ready is True
    assert event.local_filepath.read_bytes() == b"c" * 200
    api_client.download_file.assert_not_called()
