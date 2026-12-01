"""Safe four-level sample sharding with a per-leaf NPZ limit."""

from collections.abc import Iterable, Iterator
from contextlib import ExitStack, contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from .storage import (
    StoragePreflightError,
    _mount_id,
    _verified_output,
)


_SAMPLE_NAME = re.compile(r"^([0-9a-f]{64})\.npz$")


def _slot_components(ordinal: int) -> tuple[str, str, str, str]:
    """Map publication order to three sequential levels and a numeric leaf."""
    if type(ordinal) is not int or ordinal < 0 or ordinal >= 64**5:
        raise ValueError("sample catalog has exhausted its 64-way directory capacity")
    leaf = ordinal // 64
    return tuple(f"{(leaf >> shift) & 63:02d}" for shift in (18, 12, 6, 0))


def _catalog_path(root: Path) -> Path:
    return root / ".sample-catalog.sqlite3"


def _catalog_connection(root: Path, *, recover: bool = True) -> sqlite3.Connection:
    database = _catalog_path(root)
    try:
        info = database.lstat()
    except FileNotFoundError:
        pass
    else:
        if not stat.S_ISREG(info.st_mode):
            raise StoragePreflightError(f"Sample catalog must be a regular file: {database}")
    connection = sqlite3.connect(database, timeout=30)
    connection.execute(
        "CREATE TABLE IF NOT EXISTS samples ("
        "sample_name TEXT PRIMARY KEY, relative_path TEXT NOT NULL UNIQUE, "
        "ordinal INTEGER NOT NULL UNIQUE)"
    )
    connection.executescript(
        "CREATE TABLE IF NOT EXISTS curation_samples ("
        "sample_name TEXT PRIMARY KEY,relative_path TEXT NOT NULL,release TEXT NOT NULL,"
        "hierarchy_json TEXT NOT NULL,hierarchy_key TEXT NOT NULL,source_id TEXT NOT NULL);"
        "CREATE INDEX IF NOT EXISTS curation_samples_page ON curation_samples(release,hierarchy_key,source_id);"
        "CREATE TABLE IF NOT EXISTS curation_releases (release TEXT PRIMARY KEY,sample_count INTEGER NOT NULL,direct_count INTEGER NOT NULL);"
        "CREATE TABLE IF NOT EXISTS curation_nodes (release TEXT NOT NULL,path_key TEXT NOT NULL,parent_key TEXT NOT NULL,label TEXT NOT NULL,hierarchy_json TEXT NOT NULL,sample_count INTEGER NOT NULL,direct_count INTEGER NOT NULL,PRIMARY KEY(release,path_key));"
        "CREATE INDEX IF NOT EXISTS curation_nodes_children ON curation_nodes(release,parent_key,label);"
        "CREATE TABLE IF NOT EXISTS curation_errors (sample_name TEXT PRIMARY KEY,relative_path TEXT NOT NULL,message TEXT NOT NULL);"
        "CREATE TABLE IF NOT EXISTS curation_state (key TEXT PRIMARY KEY,value TEXT NOT NULL);"
    )
    has_rows = connection.execute("SELECT 1 FROM samples LIMIT 1").fetchone() is not None
    if has_rows:
        earliest = connection.execute(
            "SELECT relative_path FROM samples ORDER BY ordinal LIMIT 1"
        ).fetchone()[0]
        if not (root / earliest).is_file():
            connection.execute("DELETE FROM samples")
            connection.execute("DELETE FROM curation_samples")
            connection.execute("DELETE FROM curation_releases")
            connection.execute("DELETE FROM curation_nodes")
            connection.execute("DELETE FROM curation_errors")
            connection.execute("DELETE FROM curation_state")
            has_rows = False
    if not has_rows and recover:
        recovered = []
        for sample in root.rglob("*.npz"):
            relative = sample.relative_to(root)
            if len(relative.parts) != 5 or any(
                not re.fullmatch(r"(?:0[0-9]|[1-5][0-9]|6[0-3])", part)
                for part in relative.parts[:4]
            ):
                continue
            indices = [int(part) for part in relative.parts[:4]]
            leaf_index = (((indices[0] * 64 + indices[1]) * 64 + indices[2]) * 64 + indices[3])
            siblings = sorted(sample.parent.glob("*.npz"), key=lambda path: path.name)
            try:
                if not stat.S_ISREG(sample.lstat().st_mode):
                    continue
            except FileNotFoundError:
                continue
            recovered.append((sample.name, relative.as_posix(), leaf_index * 64 + siblings.index(sample)))
        if recovered:
            connection.executemany(
                "INSERT OR IGNORE INTO samples(sample_name, relative_path, ordinal) VALUES (?, ?, ?)",
                recovered,
            )
    connection.commit()
    return connection


def find_sample_path(root: str | Path, sample_name: str) -> Path:
    """Find an identity-addressed sample using the persistent catalog."""
    match = _SAMPLE_NAME.fullmatch(sample_name)
    if match is None:
        raise ValueError("sample_name must be a SHA-256 .npz filename")
    root = Path(root).resolve(strict=True)
    try:
        with open_sample_catalog(root) as catalog:
            row = catalog.execute(
                "SELECT relative_path FROM samples WHERE sample_name=?", (sample_name,)
            ).fetchone()
        if row is not None:
            sample = root / row[0]
            if stat.S_ISREG(sample.lstat().st_mode):
                return sample
    except FileNotFoundError:
        pass
    raise FileNotFoundError(f"No sharded sample {sample_name} under {root}")


def sample_name_for_identity(dataset: str, release: str, source_id: str) -> str:
    identity = json.dumps([dataset, release, source_id], separators=(",", ":")).encode("ascii")
    return sha256(identity).hexdigest() + ".npz"


@contextmanager
def open_sample_catalog(root: str | Path, *, recover: bool = True, readonly: bool = False):
    """Open the persistent sample identity catalog for repeated lookups."""
    root = Path(root)
    if readonly:
        database = _catalog_path(root)
        try:
            info = database.lstat()
        except FileNotFoundError:
            raise FileNotFoundError(f"No sample catalog under {root}")
        if not stat.S_ISREG(info.st_mode):
            raise StoragePreflightError(f"Sample catalog must be a regular file: {database}")
        connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    else:
        connection = _catalog_connection(root, recover=recover)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def catalog_contains(root: str | Path, dataset: str, release: str, source_id: str) -> bool:
    """Return whether the catalog has a published sample identity."""
    root = Path(root)
    try:
        with open_sample_catalog(root) as catalog:
            name = sample_name_for_identity(dataset, release, source_id)
            row = catalog.execute(
                "SELECT relative_path FROM samples WHERE sample_name=?", (name,)
            ).fetchone()
        return row is not None and stat.S_ISREG((root / row[0]).lstat().st_mode)
    except FileNotFoundError:
        return False


def _open_child(parent_fd: int, name: str, expected_mount_id: int) -> int:
    """Create/open a child directory without following links or crossing mounts."""
    try:
        os.mkdir(name, 0o755, dir_fd=parent_fd)
    except FileExistsError:
        pass
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
    if _mount_id(fd) != expected_mount_id:
        os.close(fd)
        raise StoragePreflightError(f"Sharded output directory {name} is on another mount")
    return fd


def _leaf_contents(directory_fd: int, max_files: int) -> tuple[set[str], int]:
    files = set()
    count = 0
    for entry in os.listdir(directory_fd):
        info = os.stat(entry, dir_fd=directory_fd, follow_symlinks=False)
        if not stat.S_ISREG(info.st_mode) or not entry.endswith(".npz"):
            raise StoragePreflightError(
                f"Unexpected entry {entry!r} in a standardized sample leaf"
            )
        files.add(entry)
        count += 1
    if count > max_files:
        raise StoragePreflightError(
            f"Sample leaf contains {count} NPZ files; maximum is {max_files}"
        )
    return files, count


@contextmanager
def allocate_sample_shard(
    root: str | Path,
    sample_name: str,
    *,
    raw_roots: Iterable[str | Path],
    expected_mount: str | Path,
    expected_source: str,
    expected_mount_root: str | Path,
    minimum_free_bytes: int,
    max_files: int = 64,
) -> Iterator[tuple[Path, int]]:
    """Yield the verified leaf and hold its parent allocation lock while writing.

    Directories are allocated sequentially: 00 through 63 at each level, with
    max_files samples in each fourth-level directory. A small SQLite catalog
    preserves identity-to-path assignments and makes retries constant-time.
    """
    match = _SAMPLE_NAME.fullmatch(sample_name)
    if match is None:
        raise ValueError("sample_name must be a SHA-256 .npz filename")
    if type(max_files) is not int or max_files < 1:
        raise ValueError("max_files must be a positive integer")
    digest = match.group(1)
    root = Path(root)
    raw_roots = tuple(raw_roots)
    with ExitStack() as stack:
        output, root_fd = stack.enter_context(_verified_output(
            root,
            raw_roots=raw_roots,
            expected_mount=expected_mount,
            expected_source=expected_source,
            expected_mount_root=expected_mount_root,
            minimum_free_bytes=minimum_free_bytes,
        ))
        if not output.is_dir():
            raise StoragePreflightError(f"Standardized dataset root {output} must already exist")
        mount_id = _mount_id(root_fd)
        lock_fd = os.open(".sample-catalog.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600, dir_fd=root_fd)
        stack.enter_context(_fd(lock_fd))
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            with open_sample_catalog(output) as catalog:
                row = catalog.execute(
                    "SELECT relative_path, ordinal FROM samples WHERE sample_name=?",
                    (sample_name,),
                ).fetchone()
                if row is None:
                    ordinal = catalog.execute("SELECT COALESCE(MAX(ordinal), -1) + 1 FROM samples").fetchone()[0]
                    components = _slot_components(ordinal)
                    relative_path = "/".join((*components, sample_name))
                    catalog.execute(
                        "INSERT INTO samples(sample_name, relative_path, ordinal) VALUES (?, ?, ?)",
                        (sample_name, relative_path, ordinal),
                    )
                    catalog.execute(
                        "INSERT INTO curation_state(key,value) VALUES ('complete','0') "
                        "ON CONFLICT(key) DO UPDATE SET value='0'"
                    )
                else:
                    relative_path, ordinal = row
                    components = _slot_components(ordinal)
                    if relative_path != "/".join((*components, sample_name)):
                        raise StoragePreflightError("Sample catalog path does not match its ordinal")
            fds = [root_fd]
            for component in components:
                fd = _open_child(fds[-1], component, mount_id)
                stack.enter_context(_fd(fd))
                fds.append(fd)
            leaf = output.joinpath(*components)
            leaf_fd = fds[-1]
            files, count = _leaf_contents(leaf_fd, max_files)
            if sample_name not in files and count >= max_files:
                raise StoragePreflightError("Allocated fourth-level numeric leaf is full")
            # Recheck the exact leaf and target filename on the expected mount.
            with _verified_output(
                leaf,
                raw_roots=raw_roots,
                expected_mount=expected_mount,
                expected_source=expected_source,
                expected_mount_root=expected_mount_root,
                minimum_free_bytes=minimum_free_bytes,
                entry_name=sample_name,
            ) as (verified_leaf, verified_fd):
                if not os.path.samestat(os.fstat(leaf_fd), os.fstat(verified_fd)):
                    raise StoragePreflightError(f"Sample leaf {leaf} changed during allocation")
                # The root catalog lock remains held until publication finishes.
                yield verified_leaf, verified_fd
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)


@contextmanager
def _fd(fd: int) -> Iterator[int]:
    try:
        yield fd
    finally:
        os.close(fd)
