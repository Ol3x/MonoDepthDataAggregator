"""Read-only Linux storage checks for a configured output directory."""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager, ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import sys


_MOUNTINFO = Path("/proc/self/mountinfo")
_MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


class StoragePreflightError(RuntimeError):
    """An output directory could not be verified."""


@dataclass(frozen=True)
class _Mount:
    target: Path
    source: str
    root: Path
    device: str

    def filesystem_path(self, path: Path) -> Path:
        try:
            return self.root / path.relative_to(self.target)
        except ValueError as exc:
            raise StoragePreflightError(
                f"{path} is outside reported mount {self.target}. Check for storage changes."
            ) from exc


def _mount_field(value: str) -> str:
    return _MOUNT_ESCAPE.sub(lambda escape: chr(int(escape[1], 8)), value)


def _read_mounts() -> dict[int, _Mount]:
    mounts = {}
    try:
        # Procfs uses ASCII spaces and newlines as separators. Other
        # whitespace can be part of a mount path.
        for line in os.fsdecode(_MOUNTINFO.read_bytes()).split("\n"):
            if not line:
                continue
            before, after = line.split(" - ", 1)
            mount_id, _, device, root, target, *_ = before.split(" ")
            _, source, _ = after.split(" ", 2)
            mounts[int(mount_id)] = _Mount(
                Path(_mount_field(target)), _mount_field(source), Path(_mount_field(root)), device
            )
    except (OSError, ValueError) as exc:
        raise StoragePreflightError(f"Cannot read Linux mount information: {exc}") from exc
    return mounts


@contextmanager
def _open_directory(path: Path, *, readable: bool = False) -> Iterator[int]:
    access = os.O_RDONLY if readable else os.O_PATH
    fd = os.open(path, access | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if os.readlink(f"/proc/self/fd/{fd}") != str(path):
            raise StoragePreflightError(
                f"Directory {path} changed while opening it. Retry the preflight."
            )
        yield fd
    finally:
        os.close(fd)


def _mount_id(fd: int) -> int:
    with Path(f"/proc/self/fdinfo/{fd}").open(encoding="ascii") as info:
        for line in info:
            if line.startswith("mnt_id:"):
                return int(line.partition(":")[2])
    raise StoragePreflightError("Directory mount ID is unavailable in Linux procfs.")


def _mount_for_fd(fd: int, mounts: dict[int, _Mount]) -> _Mount:
    # The open descriptor identifies the active mount even at a stacked mount point.
    try:
        return mounts[_mount_id(fd)]
    except (KeyError, ValueError) as exc:
        raise StoragePreflightError(
            "Cannot identify directory mount. Check for storage changes."
        ) from exc


def _absolute(path: str | Path, label: str) -> Path:
    path = Path(path)
    if not path.is_absolute():
        raise ValueError(f"{label} must be an absolute path")
    return path


def _resolve_directory(path: Path) -> tuple[Path, Path]:
    """Return the resolved path and its nearest existing directory."""
    try:
        try:
            resolved = path.resolve(strict=True)
        except FileNotFoundError:
            resolved = path.resolve()
        for candidate in (resolved, *resolved.parents):
            try:
                mode = candidate.stat().st_mode
            except FileNotFoundError:
                continue
            if not stat.S_ISDIR(mode):
                raise NotADirectoryError(str(candidate))
            return resolved, candidate
    except (OSError, RuntimeError, ValueError) as exc:
        raise StoragePreflightError(f"Cannot resolve directory {path}: {exc}") from exc
    raise StoragePreflightError(f"No existing parent directory for {path}")


def _overlaps(first: Path, second: Path) -> bool:
    return first.is_relative_to(second) or second.is_relative_to(first)


def _check_raw_roots(
    output: Path, output_mount: _Mount, raw_roots: Iterable[Path], mounts: dict[int, _Mount]
) -> None:
    output_location = output_mount.filesystem_path(output)
    for path in raw_roots:
        raw, existing = _resolve_directory(path)
        if _overlaps(output, raw):
            raise StoragePreflightError(f"Output {output} overlaps raw root {path}")

        with _open_directory(existing) as fd:
            raw_mount = _mount_for_fd(fd, mounts)
        if raw_mount.device == output_mount.device and _overlaps(
            output_location, raw_mount.filesystem_path(raw)
        ):
            raise StoragePreflightError(f"Output {output} overlaps raw root {path} through a mount")

        # A mount inside a raw tree can expose files from another filesystem.
        for mount in mounts.values():
            if (
                mount.device == output_mount.device
                and raw in mount.target.parents
                and _overlaps(output_location, mount.root)
            ):
                raise StoragePreflightError(f"Output {output} overlaps raw root {path} through a mount")


def preflight_output(
    destination: str | Path,
    *,
    raw_roots: Iterable[str | Path],
    expected_mount: str | Path,
    expected_source: str,
    minimum_free_bytes: int,
    expected_mount_root: str | Path = "/",
) -> Path:
    """Verify storage and return the resolved destination without creating it.

    Supply every configured raw root and the known Linux mount point, source
    and filesystem root for the destination. For a missing destination, check
    its nearest existing ancestor. The free-space check is a snapshot.
    """
    with _verified_output(
        destination,
        raw_roots=raw_roots,
        expected_mount=expected_mount,
        expected_source=expected_source,
        expected_mount_root=expected_mount_root,
        minimum_free_bytes=minimum_free_bytes,
    ) as (output, _):
        return output


@contextmanager
def _verified_output(
    destination: str | Path,
    *,
    raw_roots: Iterable[str | Path],
    expected_mount: str | Path,
    expected_source: str,
    expected_mount_root: str | Path,
    minimum_free_bytes: int,
    entry_name: str | None = None,
) -> Iterator[tuple[Path, int]]:
    """Verify the output tree, or hold its directory open for a single flat write."""
    if sys.platform != "linux":
        raise StoragePreflightError("Output preflight requires Linux procfs mount information.")
    output_path = _absolute(destination, "destination")
    expected_target = _absolute(expected_mount, "expected_mount")
    expected_root = _absolute(expected_mount_root, "expected_mount_root")
    expected_identity = (expected_target, expected_source, expected_root)
    raw_paths = tuple(_absolute(path, "raw root") for path in raw_roots)
    if not isinstance(expected_source, str) or not expected_source:
        raise ValueError("expected_source must name the intended mount source")
    if type(minimum_free_bytes) is not int or minimum_free_bytes < 1:
        raise ValueError("minimum_free_bytes must be a positive integer")
    if entry_name is not None and (
        not entry_name or entry_name in {".", ".."} or "/" in entry_name or "\0" in entry_name
    ):
        raise ValueError("entry_name must be a single filename")

    output, existing = _resolve_directory(output_path)
    if entry_name is not None and output != existing:
        raise StoragePreflightError(f"Output directory {output} must already exist")
    with ExitStack() as directories:
        try:
            fd = directories.enter_context(_open_directory(existing, readable=entry_name is not None))
            mounts = _read_mounts()
            mount = _mount_for_fd(fd, mounts)
            if (mount.target, mount.source, mount.root) != expected_identity:
                raise StoragePreflightError(
                    f"Expected mount {expected_target} from {expected_source} (root {expected_root})"
                    f" for {output}, found {mount.target} from {mount.source} (root {mount.root})"
                )
            if entry_name is not None:
                # The flat writer uses an anonymous file and this exact direct child.
                entry_path = output / entry_name
                if any(entry.target.is_relative_to(entry_path) for entry in mounts.values()):
                    raise StoragePreflightError(f"Output file {entry_path} intersects a nested mount")
            elif any(output in entry.target.parents for entry in mounts.values()):
                raise StoragePreflightError(f"Output {output} contains a nested mount")
            _check_raw_roots(output, mount, raw_paths, mounts)

            stats = os.fstatvfs(fd)
            if stats.f_flag & os.ST_RDONLY:
                raise StoragePreflightError(f"Output directory {existing} is on a read-only mount")
            if not os.access(f"/proc/self/fd/{fd}", os.W_OK | os.X_OK, effective_ids=True):
                raise StoragePreflightError(
                    f"Output directory {existing} requires write and search permission"
                )
            if stats.f_files and not stats.f_favail:
                raise StoragePreflightError(f"Mount at {mount.target} has no available file entries")
            available = stats.f_bavail * stats.f_frsize
            if available < minimum_free_bytes:
                raise StoragePreflightError(
                    f"Mount at {mount.target} has {available} bytes available for {output}. "
                    f"At least {minimum_free_bytes} bytes are required."
                )
        except OSError as exc:
            raise StoragePreflightError(f"Cannot verify storage for {output}: {exc}") from exc
        yield output, fd
