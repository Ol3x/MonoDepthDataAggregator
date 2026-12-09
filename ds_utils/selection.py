"""Persistent, project-scoped selection rules for published samples."""

from dataclasses import dataclass
from fcntl import LOCK_EX, flock
import json
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile

from .storage import _check_raw_roots, _mount_for_fd, _open_directory, _read_mounts
from .writer import _nonempty_text


@dataclass(frozen=True)
class Scope:
    dataset: str
    release: str | None = None
    hierarchy: tuple[str, ...] = ()
    source_id: str | None = None

    def __post_init__(self):
        if not _nonempty_text(self.dataset):
            raise ValueError("selection dataset must be nonempty text")
        if self.release is not None and not _nonempty_text(self.release):
            raise ValueError("selection release must be nonempty text")
        if not isinstance(self.hierarchy, tuple) or not all(
            _nonempty_text(part) for part in self.hierarchy
        ):
            raise ValueError("selection hierarchy must contain nonempty names")
        if self.source_id is not None and (
            not _nonempty_text(self.source_id) or self.release is None or self.hierarchy
        ):
            raise ValueError("a sample rule requires --release and an empty hierarchy")


def is_selected(rules, dataset, release, hierarchy, source_id, default_include=False):
    """Resolve exact sample, deepest hierarchy, release, then dataset rules."""
    exact = Scope(dataset, release, source_id=source_id)
    if exact in rules:
        return rules[exact]
    for depth in range(len(hierarchy), -1, -1):
        prefix = Scope(dataset, release, hierarchy[:depth])
        if prefix in rules:
            return rules[prefix]
        prefix = Scope(dataset, hierarchy=hierarchy[:depth])
        if depth and prefix in rules:
            return rules[prefix]
    return rules.get(Scope(dataset), default_include)


def is_hierarchy_selected(rules, dataset, release, hierarchy, default_include=False):
    """Resolve inherited hierarchy rules without treating a category as a sample."""
    for depth in range(len(hierarchy), -1, -1):
        prefix = hierarchy[:depth]
        release_scope = Scope(dataset, release, prefix)
        if release_scope in rules:
            return rules[release_scope]
        if depth:
            dataset_scope = Scope(dataset, hierarchy=prefix)
            if dataset_scope in rules:
                return rules[dataset_scope]
    return rules.get(Scope(dataset), default_include)


def read_project(path, *, required=False):
    """Read rules and default policy from the same atomic project snapshot."""
    if not path.parent.is_dir():
        raise ValueError(f"project directory does not exist: {path.parent}")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        if required:
            raise
        return {}, False
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("project selection must be a regular file")
        document = json.load(stream)
    return parse_project(document)


def parse_project(document):
    version = document.get("version") if isinstance(document, dict) else None
    expected_keys = (
        {"version", "rules"}
        if version == 1 else {"version", "default_include", "rules"}
    )
    if (
        not isinstance(document, dict)
        or set(document) != expected_keys
        or type(version) is not int
        or version not in (1, 2)
        or not isinstance(document["rules"], list)
        or (version == 2 and type(document["default_include"]) is not bool)
    ):
        raise ValueError("expected a version 1 or version 2 project selection file")
    rules = {}
    for item in document["rules"]:
        if (
            not isinstance(item, list)
            or len(item) != 5
            or not isinstance(item[2], list)
            or type(item[4]) is not bool
        ):
            raise ValueError("invalid project selection rule")
        dataset, release, hierarchy, source_id, selected = item
        scope = Scope(dataset, release, tuple(hierarchy), source_id)
        if scope in rules:
            raise ValueError("duplicate project selection rule")
        rules[scope] = selected
    return rules, document.get("default_include", False)


def project_document(rules, default_include):
    records = [
        [scope.dataset, scope.release, list(scope.hierarchy), scope.source_id, selected]
        for scope, selected in rules.items()
    ]
    return {"version": 2, "default_include": default_include, "rules": sorted(records, key=json.dumps)}


def read_default_include(path: Path):
    return read_project(path)[1]


def read_rules(path: Path, *, required=False):
    return read_project(path, required=required)[0]


def update_rule(path: Path, scope: Scope, selected: bool | None, *, protected_roots):
    """Set one rule, or clear it with None, and atomically save the project."""
    parent = path.parent.resolve(strict=True)
    with _open_directory(parent, readable=True) as directory:
        flock(directory, LOCK_EX)
        mounts = _read_mounts()
        _check_raw_roots(parent, _mount_for_fd(directory, mounts), protected_roots, mounts)

        # Use the open directory for reads, writes and rename so an ancestor
        # rename cannot redirect a project edit to an unchecked directory.
        anchored = Path(f"/proc/self/fd/{directory}")
        rules, default_include = read_project(anchored / path.name)
        if selected is None:
            if scope not in rules:
                return
            del rules[scope]
        else:
            if scope in rules and rules[scope] == selected:
                return
            rules[scope] = selected

        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=anchored, delete=False) as stream:
            temp = Path(stream.name)
            try:
                json.dump(
                    project_document(rules, default_include),
                    stream, indent=2,
                )
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temp.name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
                os.fsync(directory)
            finally:
                temp.unlink(missing_ok=True)


def update_default_include(path: Path, default_include: bool, *, protected_roots):
    """Set the project's fallback selection for samples without a matching rule."""
    if type(default_include) is not bool:
        raise ValueError("default_include must be a boolean")
    parent = path.parent.resolve(strict=True)
    with _open_directory(parent, readable=True) as directory:
        flock(directory, LOCK_EX)
        mounts = _read_mounts()
        _check_raw_roots(parent, _mount_for_fd(directory, mounts), protected_roots, mounts)
        anchored = Path(f"/proc/self/fd/{directory}")
        rules, current = read_project(anchored / path.name)
        if current == default_include:
            return
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=anchored, delete=False) as stream:
            temp = Path(stream.name)
            try:
                json.dump(
                    project_document(rules, default_include),
                    stream, indent=2,
                )
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temp.name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
                os.fsync(directory)
            finally:
                temp.unlink(missing_ok=True)
