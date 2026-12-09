"""Live, paged curation queries over the authoritative sample catalog."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
from pathlib import Path, PurePosixPath
import sqlite3

from .selection import is_hierarchy_selected


_PAGE_SIZE = 100


def _hierarchy_key(parts):
    """Encode hierarchy components into a delimiter-safe, prefix-sortable key."""
    return "/" + "/".join(part.encode("utf-8").hex() for part in parts) + "/"


def _prefix_upper_bound(key):
    # Encoded components contain only hexadecimal digits; '/' sorts before '0'.
    return key[:-1] + "0"


def _safe_relative_path(value):
    relative = PurePosixPath(value)
    if relative.is_absolute() or ".." in relative.parts or str(relative) != value:
        raise ValueError("sample catalog contains an invalid relative path")
    return relative


@dataclass(frozen=True)
class CatalogSample:
    release: str
    hierarchy: tuple[str, ...]
    source_id: str
    path: Path
    hierarchy_key: str


def _state_value(connection, key):
    row = connection.execute(
        "SELECT value FROM curation_state WHERE key=?", (key,)
    ).fetchone()
    return row[0] if row else None


def _available(connection):
    # Older catalogs have no availability flag and remain readable. Wipe sets
    # it to zero before removing files, so open GUI sessions hide them at once.
    return _state_value(connection, "available") != "0"


def _register_metadata(connection, sample_name, relative_path, metadata):
    """Maintain hierarchy rows in the same transaction as sample state."""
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
    return True


def register_published_sample(root, sample_name, relative_path, metadata, *, support_status=None):
    """Commit curation visibility and KPI state with a completed publication."""
    from .sharding import open_sample_catalog

    root = Path(root)
    relative = _safe_relative_path(relative_path)
    sample_path = root.joinpath(*relative.parts)
    if not sample_path.is_file() or sample_path.is_symlink():
        raise ValueError(f"published archive is not a regular sample file: {relative_path}")

    with open_sample_catalog(root, recover=False) as connection:
        row = connection.execute(
            "SELECT relative_path FROM samples WHERE sample_name=?", (sample_name,)
        ).fetchone()
        if row is None or row[0] != relative_path:
            raise ValueError(f"published sample is missing from its identity catalog: {sample_name}")
        _register_metadata(connection, sample_name, relative_path, metadata)
        generation_row = connection.execute(
            "SELECT generation FROM dataset_state WHERE dataset=?", (metadata["dataset"],)
        ).fetchone()
        generation = generation_row[0] if generation_row else 0
        connection.execute(
            "INSERT INTO source_state(sample_name,dataset,release,source_id,status,message,generation) "
            "VALUES (?,?,?,?,?,'',?) ON CONFLICT(sample_name) DO UPDATE SET "
            "dataset=excluded.dataset,release=excluded.release,source_id=excluded.source_id,status=excluded.status,"
            "message='',generation=excluded.generation",
            (sample_name, metadata["dataset"], metadata["release"], metadata["source_id"], "standardized-supported", generation),
        )
        connection.execute(
            "INSERT INTO curation_state(key,value) VALUES ('available','1') "
            "ON CONFLICT(key) DO UPDATE SET value='1'"
        )


def hide_samples_for_wipe(root):
    """Atomically hide a dataset and clear its live KPI before file removal."""
    from .sharding import open_sample_catalog

    with open_sample_catalog(root, recover=False) as connection:
        connection.execute(
            "INSERT INTO curation_state(key,value) VALUES ('available','0') "
            "ON CONFLICT(key) DO UPDATE SET value='0'"
        )
        connection.execute("UPDATE source_state SET status='unprocessed',message=''")
        connection.execute(
            "UPDATE dataset_state SET complete=0,pending_source_digest='',implementation=''")


class CurationCatalog:
    """Read the same catalog that standardization, wiping and KPI updates."""

    def __init__(self, root, dataset):
        self.root = Path(root)
        self.dataset = dataset
        self.catalog_path = self.root / ".sample-catalog.sqlite3"
        self._db = None
        self._identity = None
        self._data_version = None
        self._pending_change = False
        self._ensure_connection()

    def _ensure_connection(self):
        try:
            info = self.catalog_path.stat()
        except FileNotFoundError:
            if self._db is None and self._identity is None:
                return False
            self.close()
            self._pending_change = True
            return True

        identity = (info.st_dev, info.st_ino)
        if self._db is not None and identity == self._identity:
            return False
        self.close()
        uri = f"{self.catalog_path.as_uri()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
        connection.execute("PRAGMA query_only=ON")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        required = {"curation_samples", "curation_releases", "curation_nodes", "curation_state"}
        if not required <= tables:
            connection.close()
            raise sqlite3.DatabaseError(
                "authoritative sample catalog lacks curation hierarchy tables"
            )
        self._db = connection
        self._identity = identity
        self._data_version = connection.execute("PRAGMA data_version").fetchone()[0]
        self._pending_change = True
        return True

    @contextmanager
    def _connection(self):
        self._ensure_connection()
        yield self._db

    def changed(self):
        """Return true after another process commits catalog changes."""
        self._ensure_connection()
        changed = self._pending_change
        self._pending_change = False
        if self._db is not None:
            version = self._db.execute("PRAGMA data_version").fetchone()[0]
            if version != self._data_version:
                self._data_version = version
                changed = True
        return changed

    def available(self):
        with self._connection() as connection:
            return connection is not None and _available(connection)

    def close(self):
        if self._db is not None:
            self._db.close()
        self._db = None
        self._identity = None
        self._data_version = None

    def total_count(self):
        with self._connection() as connection:
            if connection is None or not _available(connection):
                return 0
            row = connection.execute(
                "SELECT COALESCE(SUM(sample_count),0) FROM curation_releases"
            ).fetchone()
            return row[0]

    def included_count(self, rules, default_include, release=None, hierarchy=()):
        """Count effective inclusions using subtree counters and sparse rules."""
        with self._connection() as connection:
            if connection is None or not _available(connection):
                return 0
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
            if connection is None or not _available(connection):
                return [], False
            rows = connection.execute(
                "SELECT release,sample_count,direct_count FROM curation_releases "
                "WHERE release>? ORDER BY release LIMIT ?",
                (after or "", limit + 1),
            ).fetchall()
        return rows[:limit], len(rows) > limit

    def children(self, release, parent_key="", *, after=None, limit=_PAGE_SIZE):
        with self._connection() as connection:
            if connection is None or not _available(connection):
                return [], False
            rows = connection.execute(
                "SELECT label,path_key,hierarchy_json,sample_count,direct_count "
                "FROM curation_nodes WHERE release=? AND parent_key=? AND label>? "
                "ORDER BY label LIMIT ?",
                (release, parent_key, after or "", limit + 1),
            ).fetchall()
        return rows[:limit], len(rows) > limit

    def sample_count(self, release, hierarchy=(), *, descendants=True):
        with self._connection() as connection:
            if connection is None or not _available(connection):
                return 0
            if not hierarchy:
                row = connection.execute(
                    "SELECT sample_count FROM curation_releases WHERE release=?", (release,)
                ).fetchone()
            else:
                row = connection.execute(
                    "SELECT sample_count,direct_count FROM curation_nodes "
                    "WHERE release=? AND path_key=?", (release, _hierarchy_key(hierarchy)),
                ).fetchone()
                if row:
                    return row[0] if descendants else row[1]
        return row[0] if row else 0

    def samples(self, release, hierarchy=(), *, after=None, limit=3, descendants=True):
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
            if connection is None or not _available(connection):
                return [], False, None
            rows = connection.execute(
                "SELECT relative_path,release,hierarchy_json,source_id,hierarchy_key "
                f"FROM curation_samples WHERE {predicate} "
                "ORDER BY hierarchy_key,source_id LIMIT ?",
                parameters,
            ).fetchall()
        page = rows[:limit]
        samples = []
        for row in page:
            try:
                relative = _safe_relative_path(row[0])
            except ValueError:
                continue
            path = self.root.joinpath(*relative.parts)
            if path.is_file() and not path.is_symlink():
                samples.append(CatalogSample(
                    release=row[1], hierarchy=tuple(json.loads(row[2])),
                    source_id=row[3], path=path, hierarchy_key=row[4],
                ))
        if not page:
            next_cursor = None
        else:
            last = rows[min(limit, len(rows)) - 1]
            next_cursor = (last[4], last[3])
        return samples, len(rows) > limit, next_cursor
