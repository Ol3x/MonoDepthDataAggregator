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
        "CREATE TABLE IF NOT EXISTS source_state ("
        "sample_name TEXT PRIMARY KEY,dataset TEXT NOT NULL DEFAULT '',release TEXT NOT NULL,source_id TEXT NOT NULL,"
        "status TEXT NOT NULL CHECK(status IN ('unprocessed','standardized-supported','failed')),"
        "message TEXT NOT NULL DEFAULT '',generation INTEGER NOT NULL);"
        "CREATE INDEX IF NOT EXISTS source_state_status ON source_state(status);"
        "CREATE TABLE IF NOT EXISTS dataset_state ("
        "dataset TEXT PRIMARY KEY,source_total INTEGER NOT NULL DEFAULT 0,"
        "generation INTEGER NOT NULL DEFAULT 0,complete INTEGER NOT NULL DEFAULT 0,"
        "implementation TEXT NOT NULL DEFAULT '',source_digest TEXT NOT NULL DEFAULT '',"
        "pending_source_digest TEXT NOT NULL DEFAULT '');"
    )
    dataset_columns = {row[1] for row in connection.execute("PRAGMA table_info(dataset_state)")}
    if "source_digest" not in dataset_columns:
        connection.execute("ALTER TABLE dataset_state ADD COLUMN source_digest TEXT NOT NULL DEFAULT ''")
    if "pending_source_digest" not in dataset_columns:
        connection.execute("ALTER TABLE dataset_state ADD COLUMN pending_source_digest TEXT NOT NULL DEFAULT ''")
    source_columns = {row[1] for row in connection.execute("PRAGMA table_info(source_state)")}
    source_sql = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='source_state'"
    ).fetchone()[0]
    if "dataset" not in source_columns:
        connection.execute("ALTER TABLE source_state ADD COLUMN dataset TEXT NOT NULL DEFAULT ''")
        source_columns.add("dataset")
    if "standardized-supported" not in source_sql:
        # SQLite cannot alter a CHECK constraint. Rebuild the table in-place
        # while translating the old vocabulary to the authoritative states.
        connection.execute("DROP INDEX IF EXISTS source_state_status")
        connection.execute("DROP INDEX IF EXISTS source_state_dataset_status")
        connection.execute("ALTER TABLE source_state RENAME TO source_state_legacy")
        connection.execute(
            "CREATE TABLE source_state (sample_name TEXT PRIMARY KEY,dataset TEXT NOT NULL DEFAULT '',"
            "release TEXT NOT NULL,source_id TEXT NOT NULL,status TEXT NOT NULL "
            "CHECK(status IN ('unprocessed','standardized-supported','failed')),"
            "message TEXT NOT NULL DEFAULT '',generation INTEGER NOT NULL)"
        )
        connection.execute(
            "INSERT INTO source_state SELECT sample_name,dataset,release,source_id,"
            "CASE WHEN status IN ('supported','unverified','standardized-supported') THEN 'standardized-supported' "
            "WHEN status IN ('failed','unsupported') THEN 'failed' ELSE 'unprocessed' END,message,generation "
            "FROM source_state_legacy"
        )
        connection.execute("DROP TABLE source_state_legacy")
    connection.execute("CREATE INDEX IF NOT EXISTS source_state_status ON source_state(status)")
    connection.execute("CREATE INDEX IF NOT EXISTS source_state_dataset_status ON source_state(dataset,status)")
    has_rows = connection.execute("SELECT 1 FROM samples LIMIT 1").fetchone() is not None
    if has_rows:
        # A wipe first commits an explicit unavailable marker, then removes
        # archives. If interrupted during deletion, do not let routine catalog
        # recovery erase that marker and expose a partially wiped dataset.
        availability = connection.execute(
            "SELECT value FROM curation_state WHERE key='available'"
        ).fetchone()
        wipe_in_progress = availability is not None and availability[0] == "0"
        publication_in_progress = connection.execute(
            "SELECT 1 FROM samples s LEFT JOIN curation_samples c "
            "ON c.sample_name=s.sample_name WHERE c.sample_name IS NULL LIMIT 1"
        ).fetchone() is not None
        earliest = connection.execute(
            "SELECT relative_path FROM samples ORDER BY ordinal LIMIT 1"
        ).fetchone()[0]
        if (not (root / earliest).is_file() and not wipe_in_progress
                and not publication_in_progress):
            connection.execute("DELETE FROM samples")
            connection.execute("DELETE FROM curation_samples")
            connection.execute("DELETE FROM curation_releases")
            connection.execute("DELETE FROM curation_nodes")
            connection.execute("DELETE FROM curation_errors")
            connection.execute("DELETE FROM curation_state")
            connection.execute("UPDATE source_state SET status='unprocessed',message=''")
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


def begin_source_run(
    root: str | Path, dataset: str, source_total: int, implementation: str,
    source_samples: Iterable[tuple[str, str]],
) -> int:
    """Start an inventory generation without discarding resumable sample state."""
    if type(source_total) is not int or source_total < 0:
        raise ValueError("source_total must be a nonnegative integer")
    source_samples = list(source_samples)
    if len(source_samples) != source_total or len(set(source_samples)) != source_total:
        raise ValueError("source_total must equal the number of unique source identities")
    digest = source_inventory_digest(dataset, source_samples)
    with open_sample_catalog(root) as catalog:
        row = catalog.execute(
            "SELECT generation,source_digest,pending_source_digest FROM dataset_state WHERE dataset=?",
            (dataset,),
        ).fetchone()
        generation = (row[0] if row else 0) + 1
        active_digest = (row[2] or row[1]) if row else ""
        if active_digest and active_digest != digest:
            catalog.execute("DELETE FROM source_state WHERE dataset=?", (dataset,))
        catalog.execute(
            "INSERT INTO dataset_state(dataset,source_total,generation,complete,implementation,pending_source_digest) "
            "VALUES (?,?,?,0,?,?) ON CONFLICT(dataset) DO UPDATE SET "
            "source_total=excluded.source_total,generation=excluded.generation,"
            "complete=0,implementation=excluded.implementation,"
            "pending_source_digest=excluded.pending_source_digest",
            (dataset, source_total, generation, implementation, digest),
        )
        catalog.executemany(
            "INSERT INTO source_state(sample_name,dataset,release,source_id,status,message,generation) "
            "VALUES (?,?,?,?,'unprocessed','',?) ON CONFLICT(sample_name) DO UPDATE SET "
            "dataset=excluded.dataset,release=excluded.release,source_id=excluded.source_id,"
            "generation=excluded.generation",
            ((sample_name_for_identity(dataset, release, source_id), dataset, release, source_id, generation)
             for release, source_id in source_samples),
        )
    return generation


def record_source_state(
    root: str | Path, dataset: str, release: str, source_id: str, status: str,
    *, message: str = "", generation: int | None = None,
) -> None:
    """Record one source identity in the shared incremental sample state."""
    aliases = {"remaining": "unprocessed", "supported": "standardized-supported",
               "unverified": "standardized-supported", "unsupported": "failed"}
    status = aliases.get(status, status)
    if status not in {"unprocessed", "standardized-supported", "failed"}:
        raise ValueError(f"invalid source state {status!r}")
    with open_sample_catalog(root) as catalog:
        if generation is None:
            row = catalog.execute(
                "SELECT generation FROM dataset_state WHERE dataset=?", (dataset,)
            ).fetchone()
            generation = row[0] if row else 0
        name = sample_name_for_identity(dataset, release, source_id)
        catalog.execute(
            "INSERT INTO source_state(sample_name,dataset,release,source_id,status,message,generation) "
            "VALUES (?,?,?,?,?,?,?) ON CONFLICT(sample_name) DO UPDATE SET "
            "dataset=excluded.dataset,release=excluded.release,source_id=excluded.source_id,status=excluded.status,"
            "message=excluded.message,generation=excluded.generation",
            (name, dataset, release, source_id, status, message[:1000], generation),
        )


def finish_source_run(root: str | Path, dataset: str, generation: int) -> None:
    """Drop identities removed from the current source inventory."""
    with open_sample_catalog(root) as catalog:
        row = catalog.execute(
            "SELECT generation FROM dataset_state WHERE dataset=?", (dataset,)
        ).fetchone()
        if row is None or row[0] != generation:
            raise RuntimeError("source inventory generation changed during standardization")
        catalog.execute("DELETE FROM source_state WHERE dataset=? AND generation<>?", (dataset, generation))
        catalog.execute(
            "UPDATE dataset_state SET complete=1,source_digest=pending_source_digest,"
            "pending_source_digest='' WHERE dataset=?",
            (dataset,),
        )


def source_inventory_digest(dataset: str, source_samples: Iterable[tuple[str, str]]) -> str:
    digest = sha256()
    names = sorted(sample_name_for_identity(dataset, release, source_id)
                   for release, source_id in source_samples)
    for sample_name in names:
        digest.update(sample_name.encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def read_dataset_kpi(root: str | Path, dataset: str) -> dict[str, int | bool | str] | None:
    """Read maintained sample counters without touching raw data or NPZ files."""
    try:
        with open_sample_catalog(root, readonly=True, recover=False) as catalog:
            info = catalog.execute(
                "SELECT source_total,complete,implementation,source_digest,pending_source_digest "
                "FROM dataset_state WHERE dataset=?",
                (dataset,),
            ).fetchone()
            if info is None:
                return None
            counts = dict(catalog.execute(
                "SELECT status,COUNT(*) FROM source_state WHERE dataset=? GROUP BY status",
                (dataset,),
            ).fetchall())
    except (OSError, sqlite3.Error):
        return None
    result = {status: counts.get(status, 0) for status in
              ("unprocessed", "standardized-supported", "failed")}
    # Compatibility keys are derived aliases, never separate stored states.
    result.update(remaining=result["unprocessed"], supported=result["standardized-supported"],
                  processed=result["standardized-supported"], unverified=0, unsupported=0)
    known = sum(counts.values())
    result["unprocessed"] += max(0, info[0] - known)
    result["remaining"] = result["unprocessed"]
    result["complete"] = bool(info[1])
    result["implementation"] = info[2]
    result["source_total"] = info[0]
    result["source_digest"] = info[3]
    result["pending_source_digest"] = info[4]
    return result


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
    """Yield a verified leaf with a short allocation lock and lifecycle lease.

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
        lifecycle_fd = os.open(
            ".sample-catalog.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
            0o600, dir_fd=root_fd,
        )
        stack.enter_context(_fd(lifecycle_fd))
        # Wipe takes this lock exclusively. Concurrent publishers share it for
        # the full write and catalog publication, so deletion cannot race a
        # sample while independent writes remain concurrent.
        fcntl.flock(lifecycle_fd, fcntl.LOCK_SH)
        allocation_fd = os.open(
            ".sample-allocation.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
            0o600, dir_fd=root_fd,
        )
        stack.enter_context(_fd(allocation_fd))
        fcntl.flock(allocation_fd, fcntl.LOCK_EX)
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
                # The identity row and ordinal are committed at this point.
                # Release only the allocation lock so independent samples can
                # compress and fsync concurrently. The shared lifecycle lease
                # still excludes wipe until publication and catalog updates end.
                fcntl.flock(allocation_fd, fcntl.LOCK_UN)
                yield verified_leaf, verified_fd
        finally:
            fcntl.flock(allocation_fd, fcntl.LOCK_UN)


@contextmanager
def _fd(fd: int) -> Iterator[int]:
    try:
        yield fd
    finally:
        os.close(fd)
