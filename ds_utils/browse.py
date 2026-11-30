"""Browse, preview and select published samples by source hierarchy."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

from .preview import read_preview_arrays, show_sample
from .selection import Scope, is_selected, read_rules, update_rule
from .storage import StoragePreflightError
from .writer import _archive_metadata


@dataclass(frozen=True)
class PublishedSample:
    release: str
    hierarchy: tuple[str, ...]
    source_id: str
    path: Path


def _read_identity(archive, path, dataset):
    metadata = json.loads(archive.read("metadata.json"))
    if not isinstance(metadata, dict):
        raise ValueError("expected a metadata object")
    version = metadata.pop("schema_version", None)
    if type(version) is not int or version != 1:
        raise ValueError(f"unsupported schema version {version!r}")
    name, _ = _archive_metadata(metadata)
    if metadata["dataset"] != dataset or path.name != name:
        raise ValueError("archive location does not match its sample identity")
    return PublishedSample(
        metadata["release"], tuple(metadata["hierarchy"]), metadata["source_id"], path
    )


def published_samples(root, dataset, *, report_error):
    """Read metadata only, reporting unusable entries through report_error."""
    for path in Path(root).iterdir():
        if path.suffix != ".zip":
            continue
        try:
            if path.is_symlink() or not path.is_file():
                raise ValueError("expected a regular archive file")
            with ZipFile(path) as archive:
                sample = _read_identity(archive, path, dataset)
        except (BadZipFile, EOFError, KeyError, OSError, ValueError, RuntimeError) as exc:
            report_error(path, exc)
            continue
        yield sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", help="dataset name from config_local.py")
    parser.add_argument("hierarchy", nargs="*", help="optional hierarchy prefix, one argument per level")
    parser.add_argument("--release", help="only list or open samples from this release")
    parser.add_argument("--open", dest="source_id", help="preview this exact source ID")
    parser.add_argument("--project", type=Path, help="project selection JSON file")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--select", action="store_const", dest="edit", const="select")
    action.add_argument("--exclude", action="store_const", dest="edit", const="exclude")
    action.add_argument("--clear", action="store_const", dest="edit", const="clear")
    parser.add_argument("--sample", help="exact source ID for a selection edit")
    args = parser.parse_args()
    if args.edit and (args.project is None or args.source_id is not None):
        parser.error("selection edits require --project and cannot be combined with --open")
    if args.sample is not None and not args.edit:
        parser.error("--sample requires a selection edit")

    def report_error(path, error):
        print(f"Browse {path}: {error}", file=sys.stderr)

    try:
        from config import dataset_paths

        root = dataset_paths[args.dataset]["std"]
        prefix = tuple(args.hierarchy)
        if args.edit:
            scope = Scope(args.dataset, args.release, prefix, args.sample)
            value = {"select": True, "exclude": False, "clear": None}[args.edit]
            protected_roots = (
                path for paths in dataset_paths.values() for path in paths.values()
            )
            update_rule(args.project, scope, value, protected_roots=protected_roots)
            return
        rules = read_rules(args.project) if args.project is not None else None
        samples = [
            sample for sample in published_samples(root, args.dataset, report_error=report_error)
            if sample.hierarchy[:len(prefix)] == prefix
            and (args.release is None or sample.release == args.release)
            and (args.source_id is None or sample.source_id == args.source_id)
        ]
        if not samples:
            raise ValueError("no matching published samples")
        if args.source_id is not None:
            if len(samples) != 1:
                raise ValueError("source ID matches multiple releases; specify --release")
            show_sample(**read_preview_arrays(samples[0].path))
            return
        group = None
        for sample in sorted(samples, key=lambda item: (item.release, item.hierarchy, item.source_id)):
            current = (sample.release, *sample.hierarchy)
            if group != current:
                print(" / ".join(current))
                group = current
            status = ""
            if rules is not None:
                selected = is_selected(
                    rules, args.dataset, sample.release, sample.hierarchy, sample.source_id
                )
                status = "[x] " if selected else "[ ] "
            print(f"  {status}{sample.source_id}")
    except (BadZipFile, EOFError, ImportError, KeyError, OSError, ValueError, StoragePreflightError) as exc:
        parser.exit(1, f"Browse {args.dataset}: {exc}\n")


if __name__ == "__main__":
    main()
