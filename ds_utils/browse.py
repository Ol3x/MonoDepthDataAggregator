"""Browse, preview and select published samples by source hierarchy."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import sys
from zipfile import BadZipFile
from zlib import error as ZlibError

from .preview import _read_preview_arrays, show_sample
from .sample_io import open_sample, read_metadata
from .selection import Scope, is_selected, read_project, update_rule
from .storage import StoragePreflightError
from .writer import _archive_metadata


_ARCHIVE_ERRORS = (BadZipFile, EOFError, KeyError, OSError, ValueError, RuntimeError, ZlibError)


@dataclass(frozen=True)
class PublishedSample:
    release: str
    hierarchy: tuple[str, ...]
    source_id: str
    path: Path


def _read_identity(archive, path, dataset):
    metadata = read_metadata(archive)
    version = metadata.pop("schema_version", None)
    if type(version) is not int or version != 2:
        raise ValueError(f"unsupported schema version {version!r}")
    name, _ = _archive_metadata(metadata)
    if metadata["dataset"] != dataset or path.name != name:
        raise ValueError("archive location does not match its sample identity")
    relative = path.relative_to(path.parents[4])
    directories = relative.parts[:-1]
    if (
        len(directories) != 4
        or any(re.fullmatch(r"(?:0[0-9]|[1-5][0-9]|6[0-3])", part) is None for part in directories)
    ):
        raise ValueError("sample must be stored under its four-level identity shard")
    return PublishedSample(
        metadata["release"], tuple(metadata["hierarchy"]), metadata["source_id"], path
    )


def published_samples(root, dataset, *, report_error):
    """Read metadata only, reporting unusable entries through report_error."""
    root = Path(root).resolve()
    leaves = {}
    for path in root.rglob("*.npz"):
        try:
            relative = path.relative_to(root)
            if len(relative.parts) != 5:
                raise ValueError("sample path must have four shard directories")
            if relative.parent not in leaves:
                leaf_files = list(path.parent.glob("*.npz"))
                if len(leaf_files) > 64:
                    raise ValueError("sample leaf contains more than 64 NPZ files")
                leaves[relative.parent] = len(leaf_files)
            with open_sample(path) as archive:
                sample = _read_identity(archive, path, dataset)
        except _ARCHIVE_ERRORS as exc:
            report_error(path, exc)
            continue
        yield sample


def read_published_preview(sample, dataset, cancel_event=None):
    """Open a catalog entry again and check its identity before reading arrays."""
    try:
        with open_sample(sample.path) as archive:
            if _read_identity(archive, sample.path, dataset) != sample:
                raise ValueError("catalog identity changed since listing")
            return _read_preview_arrays(archive, cancel_event=cancel_event)
    except _ARCHIVE_ERRORS as exc:
        raise ValueError(f"Cannot preview {sample.path.name}: {exc}") from exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", nargs="?", help="dataset name from config_local.py (omit for all datasets in GUI mode)")
    parser.add_argument("hierarchy", nargs="*", help="optional hierarchy prefix, one argument per level")
    parser.add_argument("--release", help="only list or open samples from this release")
    parser.add_argument("--open", dest="source_id", help="preview this exact source ID")
    parser.add_argument("--project", type=Path, help="project selection JSON file")
    parser.add_argument("--gui", action="store_true", help="open all configured datasets for graphical curation")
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
    if args.gui and (
        args.project is None or args.edit or args.source_id is not None
        or args.hierarchy or args.release is not None or args.dataset is not None
    ):
        parser.error("--gui requires --project and no dataset filters or terminal actions")
    if not args.gui and args.dataset is None:
        parser.error("a dataset is required outside --gui mode")

    def report_error(path, error):
        print(f"Browse {path}: {error}", file=sys.stderr)

    try:
        from config import dataset_paths

        if args.gui:
            dataset_roots = {
                dataset: paths["std"] for dataset, paths in dataset_paths.items()
            }
        else:
            dataset_roots = {args.dataset: dataset_paths[args.dataset]["std"]}
        prefix = tuple(args.hierarchy)
        protected_roots = tuple(
            path for paths in dataset_paths.values() for path in paths.values()
        )
        if args.edit:
            scope = Scope(args.dataset, args.release, prefix, args.sample)
            value = {"select": True, "exclude": False, "clear": None}[args.edit]
            update_rule(args.project, scope, value, protected_roots=protected_roots)
            return
        rules, default_include = read_project(args.project) if args.project is not None else (None, False)
        if args.gui:
            from .curate import show_curation
            from .curation_catalog import CurationCatalog, curation_index_path

            catalogs = {
                dataset: CurationCatalog(
                    root, dataset, curation_index_path(args.project, dataset, root)
                )
                for dataset, root in dataset_roots.items() if Path(root).is_dir()
            }
            if not catalogs:
                raise ValueError("no configured standardized dataset directories are available")
            show_curation(
                catalogs, args.project, rules, default_include, protected_roots,
                open_sample=lambda dataset, sample, cancel_event=None: read_published_preview(
                    PublishedSample(sample.release, sample.hierarchy, sample.source_id, sample.path),
                    dataset, cancel_event,
                ),
            )
            return
        samples_by_dataset = {}
        for dataset, root in dataset_roots.items():
            try:
                samples = list(published_samples(root, dataset, report_error=report_error))
            except FileNotFoundError:
                if args.gui:
                    continue
                raise
            if not args.gui:
                samples = [
                    sample for sample in samples
                    if sample.hierarchy[:len(prefix)] == prefix
                    and (args.release is None or sample.release == args.release)
                    and (args.source_id is None or sample.source_id == args.source_id)
                ]
            if samples:
                samples_by_dataset[dataset] = sorted(
                    samples, key=lambda item: (item.release, item.hierarchy, item.source_id)
                )
        samples = [sample for group in samples_by_dataset.values() for sample in group]
        if not samples:
            raise ValueError("no matching published samples")
        samples = samples_by_dataset[args.dataset]
        if args.source_id is not None:
            if len(samples) != 1:
                raise ValueError("source ID matches multiple releases; specify --release")
            show_sample(**read_published_preview(samples[0], args.dataset))
            return
        group = None
        for sample in samples:
            current = (sample.release, *sample.hierarchy)
            if group != current:
                print(" / ".join(current))
                group = current
            status = ""
            if rules is not None:
                selected = is_selected(
                    rules, args.dataset, sample.release, sample.hierarchy, sample.source_id,
                    default_include,
                )
                status = "[x] " if selected else "[ ] "
            print(f"  {status}{sample.source_id}")
    except (BadZipFile, EOFError, ImportError, KeyError, OSError, sqlite3.Error, ValueError, StoragePreflightError) as exc:
        parser.exit(1, f"Browse {args.dataset or 'all datasets'}: {exc}\n")


def launch_gui():
    """Launch the all-dataset curation GUI using the local project file."""
    project_dir = Path("projects")
    project_dir.mkdir(exist_ok=True)
    project = project_dir / "curation.json"
    sys.argv = [sys.argv[0], "--gui", "--project", str(project)]
    main()


if __name__ == "__main__":
    main()
