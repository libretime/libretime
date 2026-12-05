import logging
import re
from subprocess import CalledProcessError
from typing import Any

from ._ffmpeg import _ffmpeg

logger = logging.getLogger(__name__)


class UnplayableFileError(Exception):
    pass


_OUT_TIME_RE = re.compile(r"out_time=(\d+):(\d+):(\d{2})\.(\d{1,6})")


def _last_out_time(stdout: str) -> float | None:
    seconds = None
    for match in _OUT_TIME_RE.finditer(stdout):
        hours, minutes, secs, fraction = match.groups()
        seconds = (
            int(hours) * 3600 + int(minutes) * 60 + int(secs) + float("0." + fraction)
        )
    return seconds


def analyze_playability(filename: str, metadata: dict[str, Any]):
    """
    Checks if a file can be played by ffmpeg.

    Two distinct kinds of damage pass a plain decode: corrupt bytes in the
    middle of a file are only reported as errors when ``-xerror`` makes
    ffmpeg fail on the first logged error, and a file truncated mid-stream
    decodes its remaining data silently — its container header still
    declares the original duration — so the actually decoded time is
    compared against that declared duration as well (when known).
    """
    try:
        result = _ffmpeg(
            *("-v", "error"),
            *("-xerror",),
            *("-i", filename),
            *("-progress", "pipe:1"),
        )
    except CalledProcessError as exception:
        logger.warning(exception)
        raise UnplayableFileError(
            "the file has damaged sections that could not be read "
            "— please re-upload it, or convert it to a fresh file first"
        ) from exception

    except OSError as exception:  # ffmpeg was not found
        logger.warning("Failed to run: %s. Is ffmpeg installed?", exception)
        return metadata

    declared = metadata.get("length_seconds")
    if declared:
        decoded = _last_out_time(result.stdout)
        # Tolerate trailing padding and rounding, but not a cut stream.
        if decoded is not None and decoded < declared - max(2.0, declared * 0.05):
            logger.warning(
                "%s: only decoded %.1fs of the declared %.1fs",
                filename,
                decoded,
                declared,
            )
            raise UnplayableFileError(
                f"the file seems incomplete: only about {decoded:.0f} seconds "
                f"of audio can be played, though it says it is "
                f"{declared:.0f} seconds long — please re-upload it"
            )

    return metadata
