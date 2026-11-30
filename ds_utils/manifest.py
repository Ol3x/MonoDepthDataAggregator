"""Create or verify a deterministic manifest of selected sample archives."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile

from .browse import _read_identity, published_samples
from .selection import is_selected, read_default_include, read_rules
from .writer import _archive_name, _nonempty_text


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _fingerprint(path, dataset, release, source_id, hierarchy=None):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"expected a regular sample archive: {path}")
        with ZipFile(stream) as archive:
            sample = _read_identity(archive, path, dataset)
        if (sample.release, sample.source_id) != (release, source_id) or (
            hierarchy is not None and sample.hierarchy != hierarchy
        ):
            raise ValueError(f"sample metadata changed: {path}")
        stream.seek(0)
        digest = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        if _stamp(before) != _stamp(os.fstat(stream.fileno())) or _stamp(before) != _stamp(
            path.stat(follow_symlinks=False)
        ):
            raise ValueError(f"archive changed while reading: {path}")
        return digest.hexdigest()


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
    return {"version": 1, "samples": entries}


def verify_manifest(document, roots):
    """Check the archived bytes listed by a version 1 manifest."""
    if (
        not isinstance(document, dict)
        or set(document) != {"version", "samples"}
        or type(document["version"]) is not int
        or document["version"] != 1
        or not isinstance(document["samples"], list)
    ):
        raise ValueError("expected a version 1 sample manifest")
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
        root = roots.get(identity[0])
        if root is None:
            raise ValueError(f"dataset is unavailable in local configuration: {identity[0]}")
        path = root / _archive_name(*identity)
        if _fingerprint(path, *identity) != entry["sha256"]:
            raise ValueError(f"archive checksum changed for source {identity[2]!r}: {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("datasets", nargs="*", help="configured datasets to include when creating")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--project", type=Path, help="selection file used to create a manifest")
    mode.add_argument("--verify", type=Path, help="existing manifest to verify")
    args = parser.parse_args()
    if args.project is not None and not args.datasets:
        parser.error("--project requires one or more dataset names")
    if args.verify is not None and args.datasets:
        parser.error("--verify uses the datasets recorded in the manifest")
    try:
        from config import dataset_paths

        roots = {name: paths["std"] for name, paths in dataset_paths.items()}
        if args.verify is not None:
            with args.verify.open(encoding="utf-8") as stream:
                manifest = json.load(stream)
            verify_manifest(manifest, roots)
            print(f"Verified {len(manifest['samples'])} sample archives")
        else:
            manifest = create_manifest(
                {name: roots[name] for name in args.datasets},
                read_rules(args.project, required=True),
                read_default_include(args.project),
            )
            print(json.dumps(manifest, indent=2, sort_keys=True))
    except (BadZipFile, EOFError, ImportError, KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Manifest: {exc}\n")


if __name__ == "__main__":
    main()
