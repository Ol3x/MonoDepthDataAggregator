"""Create or verify a deterministic manifest of selected sample archives."""

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile

import numpy as np

from .sample import validate_sample_arrays
from .browse import _read_identity, published_samples
from .selection import is_selected, parse_project, project_document, read_project
from .writer import _archive_name, _nonempty_text


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def _checked_archive(path, dataset, release, source_id, hierarchy=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"expected a regular sample archive: {path}")
        digest = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        with ZipFile(stream) as archive:
            sample = _read_identity(archive, path, dataset)
            if (sample.release, sample.source_id) != (release, source_id) or (
                hierarchy is not None and sample.hierarchy != hierarchy
            ):
                raise ValueError(f"sample metadata changed: {path}")
            yield archive, digest.hexdigest()
        if _stamp(before) != _stamp(os.fstat(stream.fileno())) or _stamp(before) != _stamp(
            path.stat(follow_symlinks=False)
        ):
            raise ValueError(f"archive changed while reading: {path}")


def _fingerprint(path, dataset, release, source_id, hierarchy=None):
    with _checked_archive(path, dataset, release, source_id, hierarchy) as (_, checksum):
        return checksum


def create_manifest(roots, rules, default_include=False):
    """Snapshot the selected identities and archive bytes across the supplied datasets."""
    def fail(path, error):
        raise ValueError(f"cannot read catalog entry {path}: {error}") from error

    entries = []
    for dataset, root in sorted(roots.items()):
        for sample in published_samples(root, dataset, report_error=fail):
            if is_selected(rules, dataset, sample.release, sample.hierarchy, sample.source_id, default_include):
                entries.append({
                    "dataset": dataset,
                    "release": sample.release,
                    "source_id": sample.source_id,
                    "sha256": _fingerprint(
                        sample.path, dataset, sample.release, sample.source_id, sample.hierarchy
                    ),
                })
    entries.sort(key=lambda entry: (entry["dataset"], entry["release"], entry["source_id"]))
    return {
        "version": 2, "datasets": sorted(roots),
        "selection": project_document(rules, default_include), "samples": entries,
    }


def _manifest_entries(document, roots):
    version = document.get("version") if isinstance(document, dict) else None
    if type(version) is not int or version not in (1, 2):
        raise ValueError("unsupported manifest version")
    keys = {"version", "samples"}
    if version == 2:
        keys.update(("datasets", "selection"))
    if set(document) != keys or not isinstance(document["samples"], list):
        raise ValueError("invalid sample manifest")
    if version == 2:
        datasets = document["datasets"]
        if (not isinstance(datasets, list) or not all(_nonempty_text(name) for name in datasets)
                or datasets != sorted(set(datasets))):
            raise ValueError("invalid manifest dataset list")
        parse_project(document["selection"])
    previous = None
    for entry in document["samples"]:
        if (
            not isinstance(entry, dict)
            or set(entry) != {"dataset", "release", "source_id", "sha256"}
            or not all(_nonempty_text(entry[key]) for key in entry)
            or re.fullmatch("[0-9a-f]{64}", entry["sha256"]) is None
        ):
            raise ValueError("invalid sample manifest entry")
        identity = entry["dataset"], entry["release"], entry["source_id"]
        if previous is not None and identity <= previous:
            raise ValueError("manifest sample identities must be unique and sorted")
        previous = identity
        if version == 2 and identity[0] not in datasets:
            raise ValueError("manifest entry outside declared datasets")
        root = roots.get(identity[0])
        if root is None:
            raise ValueError(f"dataset is unavailable in local configuration: {identity[0]}")
        path = root / _archive_name(*identity)
        yield entry, identity, path


def verify_manifest(document, roots):
    """Verify frozen archive membership and bytes, including legacy v1 manifests."""
    for entry, identity, path in _manifest_entries(document, roots):
        if _fingerprint(path, *identity) != entry["sha256"]:
            raise ValueError(f"archive checksum changed for source {identity[2]!r}: {path}")


def iter_samples(document, roots):
    """Yield (metadata, arrays) in frozen manifest order, checking each before use."""
    required = {"rgb", "range_m", "rays", "geometry_valid"}
    optional = {"source_observed", "depth_filled"}
    for entry, identity, path in _manifest_entries(document, roots):
        with _checked_archive(path, *identity) as (archive, checksum):
            if checksum != entry["sha256"]:
                raise ValueError(f"archive checksum changed for source {identity[2]!r}: {path}")
            members = archive.namelist()
            fields = {name.removesuffix(".npy") for name in members if name.endswith(".npy")}
            expected = {"metadata.json"} | {field + ".npy" for field in fields}
            if (not required <= fields <= required | optional or set(members) != expected
                    or len(members) != len(expected)):
                raise ValueError(f"unexpected, missing or duplicate sample fields: {path}")
            metadata = json.loads(archive.read("metadata.json"))
            arrays = {}
            for field in sorted(fields):
                with archive.open(field + ".npy") as member:
                    arrays[field] = np.lib.format.read_array(member, allow_pickle=False)
            validate_sample_arrays(**arrays)
        yield metadata, arrays


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datasets", nargs="*", help="configured datasets to include when creating")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--project", type=Path, help="selection file used to create a manifest")
    mode.add_argument("--verify", type=Path, help="existing manifest to verify")
    mode.add_argument("--replay", type=Path, help="repeat the recorded selection against current catalogs")
    args = parser.parse_args()
    if args.project is not None and not args.datasets:
        parser.error("--project requires one or more dataset names")
    if (args.verify or args.replay) and args.datasets:
        parser.error("verification uses the datasets recorded in the manifest")
    try:
        from config import dataset_paths

        roots = {name: paths["std"] for name, paths in dataset_paths.items()}
        if args.verify or args.replay:
            with (args.verify or args.replay).open(encoding="utf-8") as stream:
                manifest = json.load(stream)
            verify_manifest(manifest, roots)
            if args.replay:
                if manifest["version"] != 2:
                    raise ValueError("replay requires a version 2 manifest with recorded selection")
                regenerated = create_manifest(
                    {name: roots[name] for name in manifest["datasets"]},
                    *parse_project(manifest["selection"]),
                )
                if regenerated["samples"] != manifest["samples"]:
                    raise ValueError("current selection differs from the recorded manifest")
            print(f"Verified {len(manifest['samples'])} sample archives")
        else:
            manifest = create_manifest(
                {name: roots[name] for name in args.datasets},
                *read_project(args.project, required=True),
            )
            print(json.dumps(manifest, indent=2, sort_keys=True))
    except (BadZipFile, EOFError, ImportError, KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Manifest: {exc}\n")


if __name__ == "__main__":
    main()
