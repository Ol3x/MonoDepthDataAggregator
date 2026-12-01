"""Migrate legacy flat v1 ZIP samples to the v2 sharded NPZ catalog."""

import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import stat
from zipfile import BadZipFile, ZipFile

import numpy as np

from .browse import published_samples
from .sample_io import open_sample, read_arrays, read_metadata
from .storage import preflight_output
from .writer import _archive_metadata, _json_bytes, write_sample


def _read_legacy(path: Path, dataset: str):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError(f"legacy entry is not a regular file: {path}")
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError(f"legacy ZIP CRC check failed: {path}")
        members = archive.namelist()
        if len(set(members)) != len(members) or "metadata.json" not in members:
            raise ValueError(f"legacy ZIP has missing or duplicate members: {path}")
        metadata = json.loads(archive.read("metadata.json"))
        if not isinstance(metadata, dict) or metadata.pop("schema_version", None) != 1:
            raise ValueError(f"legacy ZIP is not a schema v1 sample: {path}")
        if metadata.get("dataset") != dataset:
            raise ValueError(f"legacy ZIP dataset does not match {dataset}: {path}")
        digest = sha256(_json_bytes([
            metadata["dataset"], metadata["release"], metadata["source_id"]
        ])).hexdigest()
        if path.name != digest + ".zip":
            raise ValueError(f"legacy ZIP filename does not match its identity: {path}")
        fields = {name.removesuffix(".npy") for name in members if name.endswith(".npy")}
        expected = {"metadata.json"} | {field + ".npy" for field in fields}
        required = {"rgb", "range_m", "rays", "geometry_valid"}
        optional = {"source_observed", "depth_filled"}
        if not required <= fields <= required | optional or set(members) != expected:
            raise ValueError(f"legacy ZIP has missing or unexpected fields: {path}")
        arrays = {
            field: np.load(io.BytesIO(archive.read(field + ".npy")), allow_pickle=False)
            for field in sorted(fields)
        }
    # Validate v1 metadata using today's required-field rules before migration.
    _archive_metadata(metadata)
    return metadata, arrays


def _verify_npz(path: Path, metadata: dict, expected_arrays: dict[str, np.ndarray]) -> None:
    with open_sample(path) as sample:
        loaded_metadata = read_metadata(sample)
        loaded_arrays = read_arrays(sample)
    if loaded_metadata != {"schema_version": 2, **metadata}:
        raise ValueError(f"NPZ metadata roundtrip mismatch: {path}")
    if loaded_arrays.keys() != expected_arrays.keys():
        raise ValueError(f"NPZ array fields changed during migration: {path}")
    for name, source in expected_arrays.items():
        result = loaded_arrays[name]
        equal_nan = source.dtype.kind == "f"
        if not np.array_equal(source, result, equal_nan=equal_nan):
            raise ValueError(f"NPZ array {name} changed during migration: {path}")


def migrate_dataset(
    dataset: str,
    paths: dict,
    raw_roots: tuple[Path, ...],
    *,
    expected_mount: str,
    expected_source: str,
    expected_mount_root: str,
    delete_legacy: bool,
) -> tuple[int, int]:
    root = paths["std"].resolve(strict=True)
    legacy = sorted(root.glob("*.zip"))
    if not legacy:
        print(f"{dataset}: no legacy ZIP samples", flush=True)
        return 0, 0
    estimate = sum(path.stat().st_size for path in legacy) + 1_000_000_000
    preflight_output(
        root,
        raw_roots=raw_roots,
        expected_mount=expected_mount,
        expected_source=expected_source,
        expected_mount_root=expected_mount_root,
        minimum_free_bytes=estimate,
    )
    print(
        f"{dataset}: migrating {len(legacy)} ZIP samples; reserve {estimate} bytes",
        flush=True,
    )
    identities = set()
    total_bytes = 0
    for index, old_path in enumerate(legacy, 1):
        metadata, arrays = _read_legacy(old_path, dataset)
        identity = (dataset, metadata["release"], metadata["source_id"])
        if identity in identities:
            raise ValueError(f"duplicate legacy sample identity: {identity!r}")
        identities.add(identity)
        new_path = write_sample(
            root,
            raw_roots=raw_roots,
            expected_mount=expected_mount,
            expected_source=expected_source,
            expected_mount_root=expected_mount_root,
            metadata=metadata,
            **arrays,
        )
        _verify_npz(new_path, metadata, arrays)
        total_bytes += new_path.stat().st_size
        if index % 100 == 0:
            print(f"{dataset}: verified {index}/{len(legacy)}", flush=True)

    catalog = {}

    def report_error(path, error):
        raise ValueError(f"invalid migrated catalog entry {path}: {error}") from error

    for sample in published_samples(root, dataset, report_error=report_error):
        catalog[(dataset, sample.release, sample.source_id)] = sample
    if not identities <= catalog.keys():
        missing = identities - catalog.keys()
        raise ValueError(f"migration did not publish {len(missing)} source identities")
    if delete_legacy:
        for path in legacy:
            path.unlink()
    print(
        f"{dataset}: verified={len(identities)}, npz_bytes={total_bytes}, "
        f"legacy_deleted={delete_legacy}",
        flush=True,
    )
    return len(identities), total_bytes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", action="append", help="dataset to migrate; repeatable")
    parser.add_argument("--expected-mount", required=True)
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--expected-mount-root", default="/")
    parser.add_argument(
        "--delete-legacy", action="store_true",
        help="delete flat ZIPs only after all corresponding NPZ samples verify",
    )
    args = parser.parse_args()
    try:
        from config import dataset_paths
    except (ImportError, OSError, ValueError) as exc:
        parser.exit(1, f"Migration: {exc}\n")
    selected = args.dataset or list(dataset_paths)
    unknown = set(selected) - set(dataset_paths)
    if unknown:
        parser.error(f"unknown configured dataset(s): {', '.join(sorted(unknown))}")
    raw_roots = tuple(paths["raw"] for paths in dataset_paths.values())
    try:
        totals = [migrate_dataset(
            dataset,
            dataset_paths[dataset],
            raw_roots,
            expected_mount=args.expected_mount,
            expected_source=args.expected_source,
            expected_mount_root=args.expected_mount_root,
            delete_legacy=args.delete_legacy,
        ) for dataset in selected]
        print(f"Migration complete: {sum(count for count, _ in totals)} samples")
    except (BadZipFile, EOFError, KeyError, OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"Migration: {exc}\n")


if __name__ == "__main__":
    main()
