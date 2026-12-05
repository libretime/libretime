import shutil
from datetime import timedelta
from pathlib import Path
from queue import Queue
from unittest.mock import patch

import pytest

from libretime_analyzer.pipeline import Pipeline, PipelineOptions, PipelineStatus
from libretime_analyzer.pipeline.analyze_playability import UnplayableFileError
from libretime_analyzer.status_reporter import StatusReporter

from ..conftest import AUDIO_FILENAME, AUDIO_IMPORT_DEST
from ..fixtures import FILE_INVALID_TRUNCATED


def test_run_analysis(src_dir: Path, dest_dir: Path):
    queue = Queue()
    Pipeline.run_analysis(
        queue,
        str(src_dir / AUDIO_FILENAME),
        str(dest_dir),
        AUDIO_FILENAME,
        PipelineOptions(),
    )
    metadata = queue.get()

    assert metadata["track_title"] == "Test Title"
    assert metadata["artist_name"] == "Test Artist"
    assert metadata["album_title"] == "Test Album"
    assert metadata["year"] == "1999"
    assert metadata["genre"] == "Test Genre"
    assert metadata["mime"] == "audio/mp3"
    assert metadata["length_seconds"] == pytest.approx(15.0, abs=0.1)
    assert metadata["length"] == str(timedelta(seconds=metadata["length_seconds"]))
    assert (dest_dir / AUDIO_IMPORT_DEST).exists()


def test_run_analysis_reports_failure_cause(tmp_path: Path, dest_dir: Path):
    """
    A truncated file must come back with a reason the uploader can read.

    Regression: the failure metadata used to die inside run_analysis
    (raised without queue.put), so the report step could only ever send
    a generic sentence.
    """
    src = tmp_path / "s1-truncated.mp3"
    shutil.copy(FILE_INVALID_TRUNCATED, src)

    queue = Queue()
    with pytest.raises(UnplayableFileError):
        Pipeline.run_analysis(
            queue,
            str(src),
            str(dest_dir),
            src.name,
            PipelineOptions(),
        )

    metadata = queue.get()
    assert metadata["import_status"] == PipelineStatus.FAILED
    assert "incomplete" in metadata["reason"]


def test_report_success_maps_failure_reason_to_comment():
    """
    The REST API has no reason field; the comment field is the channel.
    """
    with patch(
        "libretime_analyzer.status_reporter.StatusReporter._send_http_request"
    ) as send:
        StatusReporter.report_success(
            "http://example.invalid/rest/media/1",
            "key",
            {"import_status": 2, "reason": "the file seems incomplete"},
        )

    request = send.call_args[0][0]
    assert "the file seems incomplete" in request.data
    assert "comment" in request.data
    assert "reason" not in request.data
