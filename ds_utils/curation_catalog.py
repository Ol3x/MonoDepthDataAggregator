"""Incremental metadata index and paged queries for large curation catalogs."""

from dataclasses import dataclass
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sqlite3
from threading import Event
import time
from zipfile import BadZipFile
from zlib import error as ZlibError

from .sample_io import open_sample, read_metadata
from .selection import is_hierarchy_selected
from .sharding import open_sample_catalog


_ARCHIVE_ERRORS = (BadZipFile, EOFError, IndexError, KeyError, OSError, RuntimeError, TypeError, UnicodeError, ValueError, ZlibError)
_BATCH_SIZE = 128
_PAGE_SIZE = 100


def curation_index_path(project, dataset, root):
    """Return an ignored local index path, independent of standardized storage."""
    identity = f"{dataset}\0{Path(root).resolve()}".encode("utf-8")
    directory = Path(project).parent / ".curation-index"
    return directory / f"{sha256(identity).hexdigest()}.sqlite3"


@contextmanager
def _index_connection(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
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
    try:
        with connection:
            yield connection
    finally:
        connection.close()


@dataclass(frozen=True)
class CatalogSample:
    release: str
    hierarchy: tuple[str, ...]
    source_id: str
    path: Path
    hierarchy_key: str


@dataclass(frozen=True)
class CatalogProgress:
    dataset: str
    indexed: int
    errors: int
    scanned: int
    total: int
    complete: bool
    error: str | None = None


def _hierarchy_key(parts):
    """Encode hierarchy components into a delimiter-safe, prefix-sortable key."""
    return "/" + "/".join(part.encode("utf-8").hex() for part in parts) + "/"


def _prefix_upper_bound(key):
    # Encoded components contain only hexadecimal digits; '/' sorts before '0'.
    return key[:-1] + "0"


def _read_archive_metadata(root, dataset, sample_name, relative_path):
    from .writer import _archive_metadata

    relative = PurePosixPath(relative_path)
    if (
        relative.is_absolute() or ".." in relative.parts or str(relative) != relative_path
        or len(relative.parts) != 5
        or relative.name != sample_name
    ):
        raise ValueError("sample catalog contains an invalid relative path")
    if any(not part.isdecimal() or not 0 <= int(part) < 64 for part in relative.parts[:4]):
        raise ValueError("sample catalog contains an invalid shard path")
    path = root.joinpath(*relative.parts)
    with open_sample(path) as archive:
        metadata = read_metadata(archive)
    version = metadata.pop("schema_version", None)
    if type(version) is not int or version != 2:
        raise ValueError(f"unsupported sample schema version {version!r}")
    if metadata.get("dataset") != dataset:
        raise ValueError("sample metadata dataset does not match its catalog")
    identity, _ = _archive_metadata(metadata)
    if identity != sample_name:
        raise ValueError("sample path does not match its source identity")
    return metadata


def _state_int(connection, key, default=0):
    row = connection.execute("SELECT value FROM curation_state WHERE key=?", (key,)).fetchone()
    return int(row[0]) if row else default


def _set_state(connection, key, value):
    connection.execute(
        "INSERT INTO curation_state(key,value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )


def _catalog_identity(connection):
    total = connection.execute("SELECT COALESCE(MAX(ordinal)+1,0) FROM samples").fetchone()[0]
    first = connection.execute(
        "SELECT sample_name FROM samples ORDER BY ordinal LIMIT 1"
    ).fetchone()
    last = connection.execute(
        "SELECT sample_name FROM samples ORDER BY ordinal DESC LIMIT 1"
    ).fetchone()
    return total, first[0] if first else "", last[0] if last else ""


def _register_metadata(connection, sample_name, relative_path, metadata):
    release = metadata["release"]
    hierarchy = tuple(metadata["hierarchy"])
    source_id = metadata["source_id"]
    hierarchy_json = json.dumps(hierarchy, ensure_ascii=False, separators=(",", ":"))
    full_key = _hierarchy_key(hierarchy)
    prior = connection.execute(
        "SELECT relative_path,release,hierarchy_json,hierarchy_key,source_id "
        "FROM curation_samples WHERE sample_name=?", (sample_name,),
    ).fetchone()
    expected = (relative_path, release, hierarchy_json, full_key, source_id)
    if prior is not None:
        if tuple(prior) != expected:
            raise ValueError(f"curation metadata conflicts for {sample_name}")
        return False

    connection.execute(
        "INSERT INTO curation_samples(sample_name,relative_path,release,hierarchy_json,hierarchy_key,source_id) "
        "VALUES (?,?,?,?,?,?)",
        (sample_name, *expected),
    )
    connection.execute(
        "INSERT INTO curation_releases(release,sample_count,direct_count) VALUES (?,1,?) "
        "ON CONFLICT(release) DO UPDATE SET sample_count=sample_count+1, "
        "direct_count=direct_count+excluded.direct_count",
        (release, int(not hierarchy)),
    )

    parent_key = ""
    for depth, label in enumerate(hierarchy, 1):
        prefix = hierarchy[:depth]
        path_key = _hierarchy_key(prefix)
        connection.execute(
            "INSERT INTO curation_nodes(release,path_key,parent_key,label,hierarchy_json,sample_count,direct_count) "
            "VALUES (?,?,?,?,?,1,?) "
            "ON CONFLICT(release,path_key) DO UPDATE SET sample_count=sample_count+1, "
            "direct_count=direct_count+excluded.direct_count",
            (release, path_key, parent_key, label,
             json.dumps(prefix, ensure_ascii=False, separators=(",", ":")),
             int(depth == len(hierarchy))),
        )
        parent_key = path_key

    connection.execute("DELETE FROM curation_errors WHERE sample_name=?", (sample_name,))
    _set_state(connection, "indexed_count", _state_int(connection, "indexed_count") + 1)
    return True


def register_published_sample(root, sample_name, relative_path, metadata):
    """Index one archive while standardization still holds verified output access."""
    root = Path(root)
    with open_sample_catalog(root, recover=False) as connection:
        if connection.execute(
            "SELECT 1 FROM samples WHERE sample_name=?", (sample_name,)
        ).fetchone() is None:
            raise ValueError(f"published sample is missing from its identity catalog: {sample_name}")
        _register_metadata(connection, sample_name, relative_path, metadata)
        total = connection.execute(
            "SELECT COALESCE(MAX(ordinal)+1,0) FROM samples"
        ).fetchone()[0]
        indexed = _state_int(connection, "indexed_count")
        _set_state(connection, "complete", int(indexed == total))


def _record_error(connection, sample_name, relative_path, message):
    cursor = connection.execute(
        "INSERT OR IGNORE INTO curation_errors(sample_name,relative_path,message) VALUES (?,?,?)",
        (sample_name, relative_path, message[:1000]),
    )
    if cursor.rowcount:
        _set_state(connection, "error_count", _state_int(connection, "error_count") + 1)


def backfill_catalog(root, dataset, index_path, report_progress, stop_event: Event, *, batch_size=_BATCH_SIZE):
    """Index old archives in the background, checkpointing each bounded batch."""
    root = Path(root)
    if not root.is_dir():
        report_progress(CatalogProgress(dataset, 0, 0, 0, 0, True, "standardized directory is unavailable"))
        return

    try:
        with open_sample_catalog(root, recover=False, readonly=True) as source:
            total, first, last = _catalog_identity(source)
            ready = source.execute(
                "SELECT value FROM curation_state WHERE key='complete'"
            ).fetchone()
            if ready is not None and ready[0] == "1":
                indexed = source.execute("SELECT value FROM curation_state WHERE key='indexed_count'").fetchone()
                report_progress(CatalogProgress(dataset, int(indexed[0]) if indexed else total, 0, total, total, True))
                return
        with _index_connection(index_path) as connection:
            if _state_int(connection, "complete"):
                previous_total = _state_int(connection, "catalog_total", 0)
                previous_first = connection.execute(
                    "SELECT value FROM curation_state WHERE key='catalog_first'"
                ).fetchone()
                previous_last = connection.execute(
                    "SELECT value FROM curation_state WHERE key='catalog_last'"
                ).fetchone()
                replaced = (
                    total < previous_total
                    or (previous_first and previous_first[0] != first)
                    or (total == previous_total and previous_last and previous_last[0] != last)
                )
                if replaced:
                    for table in (
                        "curation_samples", "curation_releases", "curation_nodes",
                        "curation_errors", "curation_state",
                    ):
                        connection.execute(f"DELETE FROM {table}")
    except sqlite3.Error:
        pass

    try:
        with open_sample_catalog(root, recover=False, readonly=True) as source, _index_connection(index_path) as connection:
            total, _first, _last = _catalog_identity(source)
            last = _state_int(connection, "scanned_ordinal", -1)
            report_progress(CatalogProgress(
                dataset, _state_int(connection, "indexed_count"),
                _state_int(connection, "error_count"), max(last + 1, 0), total, False,
            ))
    except Exception as exc:
        report_progress(CatalogProgress(dataset, 0, 0, 0, 0, False, f"{type(exc).__name__}: {exc}"))
        return

    try:
        while not stop_event.is_set():
            with open_sample_catalog(root, recover=False, readonly=True) as source, _index_connection(index_path) as connection:
                last = _state_int(connection, "scanned_ordinal", -1)
                total = source.execute(
                    "SELECT COALESCE(MAX(ordinal)+1,0) FROM samples"
                ).fetchone()[0]
                rows = source.execute(
                    "SELECT s.sample_name,s.relative_path,s.ordinal "
                    "FROM samples AS s WHERE s.ordinal>? "
                    "ORDER BY s.ordinal LIMIT ?",
                    (last, batch_size),
                ).fetchall()
            if not rows:
                with open_sample_catalog(root, recover=False, readonly=True) as source, _index_connection(index_path) as connection:
                    total = source.execute(
                        "SELECT COALESCE(MAX(ordinal)+1,0) FROM samples"
                    ).fetchone()[0]
                    last = _state_int(connection, "scanned_ordinal", -1)
                    if total and last < total - 1:
                        # The remaining rows may already be indexed or have a
                        # recorded error. Advance the checkpoint to the current end.
                        _set_state(connection, "scanned_ordinal", total - 1)
                        last = total - 1
                    _set_state(connection, "complete", 1)
                    _set_state(connection, "catalog_total", total)
                    identity = _catalog_identity(source)
                    _set_state(connection, "catalog_first", identity[1])
                    _set_state(connection, "catalog_last", identity[2])
                    progress = CatalogProgress(
                        dataset, _state_int(connection, "indexed_count"),
                        _state_int(connection, "error_count"), max(last + 1, 0), total, True,
                    )
                report_progress(progress)
                return

            indexed = []
            errors = []
            for sample_name, relative_path, ordinal in rows:
                if stop_event.is_set():
                    return
                try:
                    metadata = _read_archive_metadata(root, dataset, sample_name, relative_path)
                except _ARCHIVE_ERRORS as exc:
                    errors.append((sample_name, relative_path, f"{type(exc).__name__}: {exc}"))
                else:
                    indexed.append((sample_name, relative_path, metadata))

            with _index_connection(index_path) as connection:
                for sample_name, relative_path, metadata in indexed:
                    _register_metadata(connection, sample_name, relative_path, metadata)
                for sample_name, relative_path, message in errors:
                    _record_error(connection, sample_name, relative_path, message)
                _set_state(connection, "scanned_ordinal", rows[-1][2])
                with open_sample_catalog(root, recover=False, readonly=True) as source:
                    total = source.execute(
                    "SELECT COALESCE(MAX(ordinal)+1,0) FROM samples"
                    ).fetchone()[0]
                progress = CatalogProgress(
                    dataset, _state_int(connection, "indexed_count"),
                    _state_int(connection, "error_count"), rows[-1][2] + 1, total, False,
                )
            if progress.scanned % (_BATCH_SIZE * 4) < batch_size:
                report_progress(progress)
    except Exception as exc:
        report_progress(CatalogProgress(dataset, 0, 0, 0, 0, False, f"{type(exc).__name__}: {exc}"))


class CurationCatalog:
    """Read-only, paged curation queries over one configured dataset root."""

    def __init__(self, root, dataset, index_path):
        self.root = Path(root)
        self.dataset = dataset
        self.index_path = Path(index_path)
        self.source_ready = False
        self._source_checked_at = 0.0
        try:
            with open_sample_catalog(self.root, recover=False, readonly=True) as source:
                row = source.execute(
                    "SELECT value FROM curation_state WHERE key='complete'"
                ).fetchone()
                self.source_ready = row is not None and row[0] == "1"
        except (OSError, sqlite3.Error):
            pass
        self._source_checked_at = time.monotonic()

    @contextmanager
    def _connection(self):
        now = time.monotonic()
        if not self.source_ready and now - self._source_checked_at >= 1.0:
            self._source_checked_at = now
            try:
                with open_sample_catalog(self.root, recover=False, readonly=True) as source:
                    row = source.execute(
                        "SELECT value FROM curation_state WHERE key='complete'"
                    ).fetchone()
                    self.source_ready = row is not None and row[0] == "1"
            except (OSError, sqlite3.Error):
                pass
        if self.source_ready:
            with open_sample_catalog(self.root, recover=False, readonly=True) as connection:
                yield connection
        else:
            with _index_connection(self.index_path) as connection:
                yield connection

    def status(self):
        if not self.root.is_dir():
            return CatalogProgress(self.dataset, 0, 0, 0, 0, True, "standardized directory is unavailable")
        with open_sample_catalog(self.root, recover=False, readonly=True) as source:
            total = source.execute("SELECT COALESCE(MAX(ordinal)+1,0) FROM samples").fetchone()[0]
        with self._connection() as connection:
            last = _state_int(connection, "scanned_ordinal", -1)
            return CatalogProgress(
                self.dataset, _state_int(connection, "indexed_count"),
                _state_int(connection, "error_count"), total if self.source_ready else max(last + 1, 0), total,
                bool(_state_int(connection, "complete")),
            )

    def total_count(self):
        if not self.root.is_dir():
            return 0
        with self._connection() as connection:
            return connection.execute(
                "SELECT COALESCE(SUM(sample_count),0) FROM curation_releases"
            ).fetchone()[0]

    def included_count(self, rules, default_include, release=None, hierarchy=()):
        """Count effective inclusions using subtree counters and sparse rules."""
        with self._connection() as connection:
            if release is None:
                rows = connection.execute(
                    "SELECT release,sample_count FROM curation_releases ORDER BY release"
                ).fetchall()
            else:
                row = connection.execute(
                    "SELECT sample_count FROM curation_releases WHERE release=?", (release,)
                ).fetchone() if not hierarchy else connection.execute(
                    "SELECT sample_count FROM curation_nodes WHERE release=? AND path_key=?",
                    (release, _hierarchy_key(hierarchy)),
                ).fetchone()
                rows = [(release, row[0] if row else 0)]

            def branch_count(current_release, prefix):
                if not prefix:
                    result = connection.execute(
                        "SELECT sample_count FROM curation_releases WHERE release=?",
                        (current_release,),
                    ).fetchone()
                else:
                    result = connection.execute(
                        "SELECT sample_count FROM curation_nodes WHERE release=? AND path_key=?",
                        (current_release, _hierarchy_key(prefix)),
                    ).fetchone()
                return result[0] if result else 0

            total = 0
            for current_release, count in rows:
                prefix = tuple(hierarchy) if release is not None else ()
                if not count:
                    continue
                current = is_hierarchy_selected(
                    rules, self.dataset, current_release, prefix, default_include
                )
                included = count if current else 0

                candidates = {}
                for scope, value in rules.items():
                    if (
                        scope.dataset == self.dataset and scope.source_id is None
                        and scope.release in (None, current_release)
                        and len(scope.hierarchy) > len(prefix)
                        and scope.hierarchy[:len(prefix)] == prefix
                    ):
                        existing = candidates.get(scope.hierarchy)
                        if existing is None or scope.release == current_release:
                            candidates[scope.hierarchy] = (scope.release, value)
                for path, (_rule_release, value) in sorted(
                    candidates.items(), key=lambda item: (len(item[0]), item[0])
                ):
                    ancestor = path[:-1]
                    inherited = is_hierarchy_selected(
                        rules, self.dataset, current_release, ancestor, default_include
                    )
                    included += (int(value) - int(inherited)) * branch_count(current_release, path)

                for scope, value in rules.items():
                    if scope.dataset != self.dataset or scope.release != current_release or scope.source_id is None:
                        continue
                    record = connection.execute(
                        "SELECT hierarchy_json FROM curation_samples WHERE release=? AND source_id=?",
                        (current_release, scope.source_id),
                    ).fetchone()
                    if record is None:
                        continue
                    sample_hierarchy = tuple(json.loads(record[0]))
                    if sample_hierarchy[:len(prefix)] != prefix:
                        continue
                    inherited = is_hierarchy_selected(
                        rules, self.dataset, current_release, sample_hierarchy, default_include
                    )
                    included += int(value) - int(inherited)
                total += included
            return total

    def releases(self, *, after=None, limit=_PAGE_SIZE):
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT release,sample_count,direct_count FROM curation_releases "
                "WHERE release>? ORDER BY release LIMIT ?",
                (after or "", limit + 1),
            ).fetchall()
        return rows[:limit], len(rows) > limit

    def children(self, release, parent_key="", *, after=None, limit=_PAGE_SIZE):
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT label,path_key,hierarchy_json,sample_count,direct_count "
                "FROM curation_nodes WHERE release=? AND parent_key=? AND label>? "
                "ORDER BY label LIMIT ?",
                (release, parent_key, after or "", limit + 1),
            ).fetchall()
        return rows[:limit], len(rows) > limit

    def direct_sample_count(self, release, hierarchy):
        if not hierarchy:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT direct_count FROM curation_releases WHERE release=?", (release,)
                ).fetchone()
        else:
            key = _hierarchy_key(hierarchy)
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT direct_count FROM curation_nodes WHERE release=? AND path_key=?",
                    (release, key),
                ).fetchone()
        return row[0] if row else 0

    def sample_count(self, release, hierarchy=(), *, descendants=True):
        if not hierarchy:
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT sample_count FROM curation_releases WHERE release=?", (release,)
                ).fetchone()
        else:
            key = _hierarchy_key(hierarchy)
            with self._connection() as connection:
                row = connection.execute(
                    "SELECT sample_count,direct_count FROM curation_nodes "
                    "WHERE release=? AND path_key=?", (release, key),
                ).fetchone()
                if row:
                    return row[0] if descendants else row[1]
        return row[0] if row else 0

    def samples(
        self, release, hierarchy=(), *, after=None, limit=3, descendants=True
    ):
        key = _hierarchy_key(hierarchy)
        if descendants and not hierarchy:
            key = "/"
        parameters = [release]
        predicate = "release=?"
        if descendants:
            predicate += " AND hierarchy_key>=? AND hierarchy_key<?"
            parameters.extend((key, _prefix_upper_bound(key)))
            if after is not None:
                after_key, after_source = after
                predicate += " AND (hierarchy_key>? OR (hierarchy_key=? AND source_id>?))"
                parameters.extend((after_key, after_key, after_source))
        else:
            predicate += " AND hierarchy_key=?"
            parameters.append(key)
            if after is not None:
                predicate += " AND source_id>?"
                parameters.append(after)
        parameters.append(limit + 1)
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT relative_path,release,hierarchy_json,source_id,hierarchy_key "
                f"FROM curation_samples WHERE {predicate} "
                "ORDER BY hierarchy_key,source_id LIMIT ?",
                parameters,
            ).fetchall()
        page = rows[:limit]
        samples = [
            CatalogSample(
                release=row[1], hierarchy=tuple(json.loads(row[2])),
                source_id=row[3], path=self.root.joinpath(*PurePosixPath(row[0]).parts),
                hierarchy_key=row[4],
            )
            for row in page
        ]
        if len(page) == 0:
            next_cursor = None
        else:
            last = page[-1]
            next_cursor = (last[4], last[3])
        return samples, (len(rows) > limit), next_cursor
