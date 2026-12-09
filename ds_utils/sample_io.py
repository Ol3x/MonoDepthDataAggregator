"""Safe readers for the canonical NPZ sample format."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat

import numpy as np

from .sample import validate_sample_arrays


REQUIRED_ARRAYS = {"rgb", "range_m", "rays", "geometry_valid"}
OPTIONAL_ARRAYS = {"source_observed", "depth_filled", "disparity_px"}


@contextmanager
def open_sample(path: str | Path):
    """Open a regular NPZ file without following a symbolic link."""
    path = Path(path)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"expected a regular NPZ sample: {path}")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"expected a regular NPZ sample: {path}")
        with np.load(stream, allow_pickle=False) as archive:
            yield archive


def read_metadata(archive) -> dict:
    """Read and validate the JSON metadata scalar stored inside an NPZ."""
    if "metadata" not in archive.files:
        raise ValueError("NPZ sample is missing its metadata field")
    encoded = np.asarray(archive["metadata"])
    if encoded.shape != () or encoded.dtype.kind not in "US":
        raise ValueError("NPZ metadata must be a non-object string scalar")
    value = encoded.item()
    if isinstance(value, bytes):
        value = value.decode("ascii")
    metadata = json.loads(value)
    if not isinstance(metadata, dict):
        raise ValueError("NPZ metadata must contain a JSON object")
    return metadata


def read_arrays(archive, *, validate: bool = True, cancel_event=None) -> dict[str, np.ndarray]:
    fields = set(archive.files)
    expected = {"metadata"} | REQUIRED_ARRAYS
    allowed = expected | OPTIONAL_ARRAYS
    if not expected <= fields <= allowed or len(archive.files) != len(fields):
        raise ValueError("NPZ sample has missing, duplicate or unexpected fields")
    arrays = {}
    for name in sorted(fields - {"metadata"}):
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("sample read cancelled")
        arrays[name] = np.asarray(archive[name])
    if cancel_event is not None and cancel_event.is_set():
        raise InterruptedError("sample read cancelled")
    if validate:
        validate_sample_arrays(**arrays)
    return arrays
