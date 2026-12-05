import shutil
from pathlib import Path

from libretime_analyzer.message_listener import MessageListener
from libretime_analyzer.pipeline import PipelineStatus

from .fixtures import FILE_INVALID_TRUNCATED


def test_spawn_analyzer_process_returns_failure_cause(tmp_path: Path, dest_dir: Path):
    """
    The caller only ever sees the returned metadata, not the exception.

    Regression: on pipeline failure the metadata used to be an empty
    dict, so the report step could not say what went wrong.
    """
    src = tmp_path / "s1-truncated.mp3"
    shutil.copy(FILE_INVALID_TRUNCATED, src)

    metadata = MessageListener.spawn_analyzer_process(
        str(src),
        str(dest_dir),
        src.name,
        {},
    )

    assert metadata["import_status"] == PipelineStatus.FAILED
    assert "incomplete" in metadata["reason"]
