"""Publish one validated draft v1 sample to verified Linux storage."""

from collections.abc import Iterable, Iterator
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import stat
from zipfile import ZipFile

import numpy as np

from .geometry import PinholeIntrinsics
from .sample import validate_sample_arrays
from .storage import StoragePreflightError, _mount_id, _open_directory, _verified_output


_IDENTITY_FIELDS = ("dataset", "release", "source_id")
_TEXT_FIELDS = (*_IDENTITY_FIELDS, "source_path", "adapter_version")
_REQUIRED_METADATA_FIELDS = {*_TEXT_FIELDS, "hierarchy", "preprocessing"}
_METADATA_FIELDS = _REQUIRED_METADATA_FIELDS | {"intrinsics"}
_INTRINSIC_FIELDS = {"fx", "fy", "cx", "cy"}
_ARCHIVE_OVERHEAD_BYTES = 64 * 1024


class SampleWriteError(RuntimeError):
    """An archive could not be written or its publication verified."""


class SampleConflictError(SampleWriteError):
    """The sample identity has different content or an incompatible directory entry."""


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def _nonempty_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def _validate_pinhole_intrinsics(intrinsics: object) -> None:
    if (
        not isinstance(intrinsics, dict)
        or set(intrinsics) != _INTRINSIC_FIELDS
        or any(type(value) not in (int, float) for value in intrinsics.values())
    ):
        raise ValueError("metadata intrinsics must provide numeric fx, fy, cx and cy")
    try:
        PinholeIntrinsics(**intrinsics)
    except (ValueError, OverflowError) as exc:
        raise ValueError(f"Invalid metadata intrinsics: {exc}") from exc


def _archive_name(dataset: str, release: str, source_id: str) -> str:
    return sha256(_json_bytes([dataset, release, source_id])).hexdigest() + ".zip"


def _archive_metadata(metadata: dict) -> tuple[str, bytes]:
    if not isinstance(metadata, dict) or not (
        _REQUIRED_METADATA_FIELDS <= metadata.keys() <= _METADATA_FIELDS
    ):
        required = ", ".join(sorted(_REQUIRED_METADATA_FIELDS))
        raise ValueError(f"metadata must contain {required}, with intrinsics as the only optional field")
    for name in _TEXT_FIELDS:
        if not _nonempty_text(metadata[name]):
            raise ValueError(f"metadata {name} must be nonempty text")
    source = metadata["source_path"]
    path = PurePosixPath(source)
    if (
        path.is_absolute()
        or "\\" in source
        or ".." in path.parts
        or not path.parts
        or str(path) != source
    ):
        raise ValueError("metadata source_path must be a normalized relative POSIX file path")
    hierarchy = metadata["hierarchy"]
    if not isinstance(hierarchy, list) or not all(_nonempty_text(part) for part in hierarchy):
        raise ValueError("metadata hierarchy must be a list of nonempty names")
    if "intrinsics" in metadata:
        _validate_pinhole_intrinsics(metadata["intrinsics"])
    parameters = metadata["preprocessing"]
    if not isinstance(parameters, dict):
        raise ValueError("metadata preprocessing must be a JSON object")
    try:
        encoded = _json_bytes({"schema_version": 1, **metadata})
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValueError("metadata preprocessing must contain finite JSON values") from exc
    if json.loads(encoded)["preprocessing"] != parameters:
        raise ValueError("metadata preprocessing must use JSON types and string keys")
    return _archive_name(*(metadata[name] for name in _IDENTITY_FIELDS)), encoded


def _write_archive(stream, metadata: bytes, arrays: dict[str, np.ndarray]) -> None:
    with ZipFile(stream, "w") as archive:
        with archive.open("metadata.json", "w", force_zip64=True) as member:
            member.write(metadata)
        for name, value in arrays.items():
            array = np.asarray(value)
            array = np.ascontiguousarray(array, dtype=array.dtype.newbyteorder("<"))
            with archive.open(name + ".npy", "w", force_zip64=True) as member:
                np.lib.format.write_array(member, array, version=(1, 0), allow_pickle=False)


@contextmanager
def _open_archive_entry(directory: int, name: str) -> Iterator[int]:
    # Inspect the inode without opening a symlink, device, or named pipe for I/O.
    fd = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=directory)
    try:
        if _mount_id(fd) != _mount_id(directory):
            raise StoragePreflightError(f"Existing archive {name} is on another mount")
        yield fd
    finally:
        os.close(fd)


def _matches_existing(stream, fd: int) -> bool:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode) or info.st_size != stream.tell():
        return False
    with open(f"/proc/self/fd/{fd}", "rb") as existing:
        stream.seek(0)
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            if existing.read(len(chunk)) != chunk:
                return False
        return not existing.read(1)


def _check_directory(output: Path, directory: int) -> None:
    with _open_directory(output) as current:
        if _mount_id(current) != _mount_id(directory) or not os.path.samestat(
            os.fstat(current), os.fstat(directory)
        ):
            raise StoragePreflightError(f"Output directory {output} changed during the write")


def write_sample(
    destination: str | Path,
    *,
    raw_roots: Iterable[str | Path],
    expected_mount: str | Path,
    expected_source: str,
    metadata: dict,
    rgb: np.ndarray,
    range_m: np.ndarray,
    rays: np.ndarray,
    geometry_valid: np.ndarray,
    source_observed: np.ndarray | None = None,
    depth_filled: np.ndarray | None = None,
    expected_mount_root: str | Path = "/",
) -> Path:
    """Publish one ZIP archive into an existing, preflighted std directory.

    Supply all configured raw roots and independently confirmed mount values.
    Keep input arrays stable throughout the call. Retrying identical content
    returns the same archive. A different archive for the identity raises
    SampleConflictError. See the draft sample contract for the archive layout.
    """
    name, encoded = _archive_metadata(metadata)
    validate_sample_arrays(
        rgb=rgb,
        range_m=range_m,
        rays=rays,
        geometry_valid=geometry_valid,
        source_observed=source_observed,
        depth_filled=depth_filled,
    )
    arrays = {"rgb": rgb, "range_m": range_m, "rays": rays, "geometry_valid": geometry_valid}
    if source_observed is not None:
        arrays["source_observed"] = source_observed
    if depth_filled is not None:
        arrays["depth_filled"] = depth_filled
    budget = len(encoded) + sum(np.asarray(value).nbytes for value in arrays.values())
    with _verified_output(
        destination,
        raw_roots=raw_roots,
        expected_mount=expected_mount,
        expected_source=expected_source,
        expected_mount_root=expected_mount_root,
        minimum_free_bytes=budget + _ARCHIVE_OVERHEAD_BYTES,
        entry_name=name,
    ) as (output, directory):
        try:
            fd = os.open(".", os.O_TMPFILE | os.O_RDWR, 0o644, dir_fd=directory)
            with os.fdopen(fd, "w+b") as stream, ExitStack() as entries:
                _write_archive(stream, encoded, arrays)
                stream.flush()
                os.fsync(stream.fileno())
                _check_directory(output, directory)
                archive_fd = stream.fileno()
                try:
                    os.link(
                        f"/proc/self/fd/{stream.fileno()}",
                        name,
                        dst_dir_fd=directory,
                        follow_symlinks=True,
                    )
                except FileExistsError:
                    archive_fd = entries.enter_context(_open_archive_entry(directory, name))
                    if not _matches_existing(stream, archive_fd):
                        raise SampleConflictError(f"Existing archive differs for {output / name}")
                os.fsync(directory)
                _check_directory(output, directory)
                # Keep the linked or compared inode open until its name is checked.
                with _open_archive_entry(directory, name) as current:
                    if not os.path.samestat(os.fstat(current), os.fstat(archive_fd)):
                        raise StoragePreflightError(
                            f"Output archive {output / name} changed during the write"
                        )
        except OSError as exc:
            raise SampleWriteError(f"Cannot write archive {output / name}: {exc}") from exc
    return output / name
