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


def _read_rules(path, *, required=False):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        if required:
            raise
        return {}
    with os.fdopen(fd, encoding="utf-8") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("project selection must be a regular file")
        document = json.load(stream)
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
    return rules


def _read_default_include(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False
    with os.fdopen(fd, encoding="utf-8") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("project selection must be a regular file")
        document = json.load(stream)
    if not isinstance(document, dict):
        raise ValueError("expected a version 1 or version 2 project selection file")
    version = document.get("version")
    if version == 1:
        return False
    if version == 2 and type(document.get("default_include")) is bool:
        return document["default_include"]
    raise ValueError("expected a version 1 or version 2 project selection file")


def read_default_include(path: Path):
    """Read a project's default inclusion policy, defaulting legacy files to exclude."""
    if not path.parent.is_dir():
        raise ValueError(f"project directory does not exist: {path.parent}")
    return _read_default_include(path)


def read_rules(path: Path, *, required=False):
    """Read a project snapshot. A new project has no selected samples."""
    if not path.parent.is_dir():
        raise ValueError(f"project directory does not exist: {path.parent}")
    return _read_rules(path, required=required)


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
        rules = _read_rules(anchored / path.name)
        default_include = _read_default_include(anchored / path.name)
        if selected is None:
            if scope not in rules:
                return
            del rules[scope]
        else:
            if scope in rules and rules[scope] == selected:
                return
            rules[scope] = selected

        records = [
            [key.dataset, key.release, list(key.hierarchy), key.source_id, value]
            for key, value in rules.items()
        ]
        records.sort(key=json.dumps)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=anchored, delete=False) as stream:
            temp = Path(stream.name)
            try:
                json.dump(
                    {"version": 2, "default_include": default_include, "rules": records},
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
        rules = _read_rules(anchored / path.name)
        current = _read_default_include(anchored / path.name)
        if current == default_include:
            return
        records = [
            [key.dataset, key.release, list(key.hierarchy), key.source_id, value]
            for key, value in rules.items()
        ]
        records.sort(key=json.dumps)
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=anchored, delete=False) as stream:
            temp = Path(stream.name)
            try:
                json.dump(
                    {"version": 2, "default_include": default_include, "rules": records},
                    stream, indent=2,
                )
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
                os.replace(temp.name, path.name, src_dir_fd=directory, dst_dir_fd=directory)
                os.fsync(directory)
            finally:
                temp.unlink(missing_ok=True)
