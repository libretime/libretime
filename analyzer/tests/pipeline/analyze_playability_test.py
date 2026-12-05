from unittest.mock import patch

import pytest

from libretime_analyzer.pipeline.analyze_playability import (
    UnplayableFileError,
    analyze_playability,
)

from ..fixtures import (
    FILE_INVALID_BITROT,
    FILE_INVALID_DRM,
    FILE_INVALID_TRUNCATED,
    FILE_INVALID_TXT,
    FILES,
)


@pytest.mark.parametrize(
    "filepath",
    [str(i.path) for i in FILES],
)
def test_analyze_playability(filepath):
    analyze_playability(filepath, {})


@pytest.mark.parametrize(
    "filepath",
    [str(i) for i in [FILE_INVALID_DRM, FILE_INVALID_TXT]],
)
def test_analyze_playability_invalid_file(filepath):
    with pytest.raises(UnplayableFileError):
        analyze_playability(filepath, {})


def test_analyze_playability_bitrot():
    # corrupt bytes mid-file: only -xerror makes ffmpeg fail on them
    with pytest.raises(UnplayableFileError):
        analyze_playability(str(FILE_INVALID_BITROT), {})


def test_analyze_playability_truncated():
    # cut stream: decodes its remaining bytes without any error, so the
    # declared duration from the surviving header is what gives it away
    with pytest.raises(UnplayableFileError, match="incomplete"):
        analyze_playability(str(FILE_INVALID_TRUNCATED), {"length_seconds": 15.0})


def test_analyze_playability_valid_with_declared_length():
    analyze_playability(str(FILES[0].path), {"length_seconds": FILES[0].length})


def test_analyze_playability_missing_ffmpeg():
    with patch(
        "libretime_analyzer.pipeline._ffmpeg.FFMPEG",
        "foobar",
    ):
        analyze_playability(str(FILES[0].path), {})


def test_analyze_playability_invalid_filepath():
    with pytest.raises(UnplayableFileError):
        analyze_playability("non-existent-file", {})


def test_analyze_playability_unknown():
    with pytest.raises(UnplayableFileError):
        analyze_playability("https://www.google.com", {})
