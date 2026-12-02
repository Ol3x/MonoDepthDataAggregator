"""Browse, preview and select published samples by source hierarchy."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3
import sys
from collections import Counter
from zipfile import BadZipFile
from zlib import error as ZlibError

from .preview import _read_preview_arrays, show_sample
from .sample_io import open_sample, read_metadata
from .selection import Scope, is_selected, read_project, update_rule
from .storage import StoragePreflightError
from .writer import _archive_metadata
from .sharding import read_dataset_kpi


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


def _human_validation_records(path):
    """Read only explicit maintainer validation rows and their official coefficients."""
    if not path.is_file():
        return {}
    records = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3 or cells[0].lower() in {"dataset", "---", ""}:
            continue
        if len(cells) < 5:
            continue
        dataset, decision, coefficient, implementation, source_digest = cells[:5]
        if decision.lower() not in {"validated", "human-validated", "complete"}:
            continue
        try:
            value = float(coefficient)
        except ValueError:
            continue
        if 0.0 <= value <= 1.0 and implementation and source_digest:
            records[dataset] = (value, implementation, source_digest)
    return records


def _print_support_report(dataset_paths):
    totals = Counter()
    awaiting = 0
    uncounted = 0
    eligible_official = set()
    records = _human_validation_records(Path(__file__).resolve().parents[1] / ".agent" / "DATASET_VALIDATION.md")
    print("Dataset | processed | supported | failed | unsupported | remaining | unverified")
    for dataset, paths in dataset_paths.items():
        try:
            from wipe import _mount_identity
            _mount_identity(Path(paths["std"]))
        except (OSError, StoragePreflightError):
            counts = None
        else:
            counts = read_dataset_kpi(paths["std"], dataset)
        if counts is None:
            uncounted += 1
            counts = {key: 0 for key in ("processed", "supported", "failed", "unsupported", "remaining", "unverified")}
            detail = "inventory unavailable"
        else:
            detail = ""
            try:
                from standardize import _implementation_fingerprint
                current = _implementation_fingerprint(dataset)
            except (KeyError, OSError):
                current = counts["implementation"]
            if counts["implementation"] and counts["implementation"] != current:
                source_total = int(counts["source_total"])
                counts.update(processed=0, supported=0, unverified=0,
                              failed=0, unsupported=0, remaining=source_total)
                detail = "outputs obsolete; run standardize"
            totals.update({key: int(counts[key]) for key in
                           ("processed", "supported", "failed", "unsupported", "remaining", "unverified")})
            source_total = int(counts["source_total"])
            if (source_total > 0 and counts["complete"] and counts["remaining"] == 0
                    and counts["failed"] == 0 and detail != "outputs obsolete; run standardize"):
                eligible_official.add(dataset)
                if (dataset not in records or records[dataset][1] != current
                        or records[dataset][2] != counts["source_digest"]):
                    awaiting += 1
        print(f"{dataset} | {counts['processed']} | {counts['supported']} | {counts['failed']} | {counts['unsupported']} | {counts['remaining']} | {counts['unverified']} {detail}")
    print("TOTAL | " + " | ".join(str(totals[key]) for key in
          ("processed", "supported", "failed", "unsupported", "remaining", "unverified")))
    current_records = {}
    for dataset, (coefficient, fingerprint, source_digest) in records.items():
        try:
            from standardize import _implementation_fingerprint
            current_state = next((read_dataset_kpi(paths["std"], dataset)
                                  for name, paths in dataset_paths.items() if name == dataset), None)
            if (dataset in eligible_official and current_state is not None
                    and fingerprint == _implementation_fingerprint(dataset)
                    and source_digest == current_state["source_digest"]):
                current_records[dataset] = coefficient
        except (KeyError, OSError):
            continue
    print(f"Official quality-weighted KPI: {sum(current_records.values()):.3f} ({len(current_records)} human-validated datasets)")
    print(f"Datasets awaiting human validation: {awaiting}")
    print(f"Configured datasets without an inventory count: {uncounted}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", nargs="?", help="dataset name from config_local.py (omit for all datasets in GUI mode)")
    parser.add_argument("hierarchy", nargs="*", help="optional hierarchy prefix, one argument per level")
    parser.add_argument("--release", help="only list or open samples from this release")
    parser.add_argument("--open", dest="source_id", help="preview this exact source ID")
    parser.add_argument("--project", type=Path, help="project selection JSON file")
    parser.add_argument("--gui", action="store_true", help="open all configured datasets for graphical curation")
    parser.add_argument("--status", action="store_true", help="compute live processed and supported sample counts")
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
    if args.status and (args.gui or args.dataset is not None or args.edit or args.source_id is not None):
        parser.error("--status cannot be combined with dataset filters or curation actions")
    if args.status:
        try:
            from config import dataset_paths
            _print_support_report(dataset_paths)
        except (ImportError, OSError, ValueError) as exc:
            parser.exit(1, f"Cannot compute support report: {exc}\n")
        return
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
