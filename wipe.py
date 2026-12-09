"""Remove standardized samples and generated artifacts under configured outputs.

Run with ``python -m wipe`` from the project's Mamba environment.

The small authoritative source-state catalog is retained when one exists;
curation projects and raw dataset roots are never removed.
"""

from pathlib import Path
import fcntl
import os
import stat

from ds_utils.storage import (
    StoragePreflightError,
    _mount_for_fd,
    _open_directory,
    _read_mounts,
    preflight_output,
)


def _mount_identity(destination: Path):
    existing = destination
    while not existing.exists():
        existing = existing.parent
    with _open_directory(existing) as fd:
        mount = _mount_for_fd(fd, _read_mounts())
    if mount.target == Path("/") or not destination.resolve().is_relative_to(mount.target):
        raise StoragePreflightError(
            f"Configured output {destination} is not on a mounted dataset volume"
        )
    return mount


def _is_below(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def _remove_entry(path: Path):
    mode = path.lstat().st_mode
    if stat.S_ISDIR(mode):
        for child in path.iterdir():
            _remove_entry(child)
        path.rmdir()
    else:
        path.unlink()


def wipe_dataset(paths, dataset_paths, *, implementation=None):
    """Clear one dataset's standardized samples, curation artifacts and state."""
    raw_roots = [entry["raw"] for entry in dataset_paths.values()]
    std = Path(paths["std"])
    viz = Path(paths["std_viz"])
    mount = _mount_identity(std)
    preflight_output(
        std, raw_roots=raw_roots, expected_mount=mount.target,
        expected_source=mount.source, expected_mount_root=mount.root,
        minimum_free_bytes=1,
    )
    viz_mount = _mount_identity(viz)
    preflight_output(
        viz, raw_roots=raw_roots, expected_mount=viz_mount.target,
        expected_source=viz_mount.source, expected_mount_root=viz_mount.root,
        minimum_free_bytes=1,
    )
    catalog = std / ".sample-catalog.sqlite3"
    retained = {catalog.name, ".sample-catalog.lock"}
    lock_fd = None
    if std.is_dir():
        lock_path = std / ".sample-catalog.lock"
        if lock_path.exists() and not stat.S_ISREG(lock_path.lstat().st_mode):
            raise StoragePreflightError(f"Sample catalog lock must be a regular file: {lock_path}")
        lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        try:
            if catalog.exists() and not stat.S_ISREG(catalog.lstat().st_mode):
                raise StoragePreflightError(f"Sample catalog must be a regular file: {catalog}")
            if catalog.is_file():
                from ds_utils.curation_catalog import hide_samples_for_wipe
                hide_samples_for_wipe(std)
            for entry in std.iterdir():
                if entry.name not in retained:
                    _remove_entry(entry)
            if catalog.is_file():
                from ds_utils.sharding import open_sample_catalog
                with open_sample_catalog(std, recover=False) as connection:
                    connection.execute("DELETE FROM samples")
                    connection.execute("DELETE FROM curation_samples")
                    connection.execute("DELETE FROM curation_releases")
                    connection.execute("DELETE FROM curation_nodes")
                    connection.execute("DELETE FROM curation_errors")
                    connection.execute("DELETE FROM source_state")
                    connection.execute(
                        "UPDATE dataset_state SET complete=0,pending_source_digest=''"
                    )
                    if implementation is not None:
                        connection.execute(
                            "UPDATE dataset_state SET implementation=?", (implementation,)
                        )
                    connection.execute("DELETE FROM curation_state")
                    connection.execute(
                        "INSERT INTO curation_state(key,value) VALUES ('available','0')"
                    )
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)
    if viz.is_dir():
        for entry in viz.iterdir():
            _remove_entry(entry)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", action="append", dest="datasets",
                        help="wipe only this configured dataset (repeat to select multiple)")
    args = parser.parse_args()
    try:
        from config import dataset_paths
    except (ImportError, OSError, ValueError) as exc:
        raise SystemExit(f"Cannot load local dataset configuration: {exc}")
    if not dataset_paths:
        raise SystemExit("No datasets are configured in config_local.py")
    missing = set(args.datasets or ()) - set(dataset_paths)
    if missing:
        parser.error("dataset is not configured: " + ", ".join(sorted(missing)))
    selected_paths = {name: paths for name, paths in dataset_paths.items()
                      if not args.datasets or name in args.datasets}
    if not selected_paths:
        raise SystemExit("No configured datasets selected")
    raw_roots = [entry["raw"] for entry in selected_paths.values()]
    destinations = [Path(path) for entry in selected_paths.values()
                    for path in (entry["std"], entry["std_viz"])]
    resolved = [path.resolve() for path in destinations]
    if any(_is_below(left, right) for i, left in enumerate(resolved)
           for right in resolved[i + 1:]):
        raise SystemExit("Refusing to wipe: configured output directories overlap")
    skipped = []
    mounts = _read_mounts()
    for dataset, paths in selected_paths.items():
        unavailable = False
        for role in ("std", "std_viz"):
            destination = Path(paths[role])
            try:
                mount = _mount_identity(destination)
                preflight_output(
                    destination, raw_roots=raw_roots, expected_mount=mount.target,
                    expected_source=mount.source, expected_mount_root=mount.root,
                    minimum_free_bytes=1,
                )
            except StoragePreflightError as exc:
                existing = destination
                while not existing.exists() and existing != existing.parent:
                    existing = existing.parent
                with _open_directory(existing) as fd:
                    actual = _mount_for_fd(fd, mounts)
                if actual.target == Path("/") and not destination.exists():
                    unavailable = True
                    continue
                raise SystemExit(f"Refusing to wipe {dataset}.{role}: {exc}")
        if unavailable:
            skipped.append(dataset)
    for dataset, paths in selected_paths.items():
        # If either configured output is unavailable, preserve both. This
        # avoids claiming a complete wipe while one destination is offline.
        if dataset in skipped:
            print(f"Skipped {dataset}: a configured output volume is unavailable", flush=True)
            continue
        wipe_dataset(paths, selected_paths)
        print(f"Wiped standardized samples and generated artifacts: {dataset}", flush=True)
    if skipped:
        print("Some configured datasets remain untouched because their storage is unavailable: "
              + ", ".join(skipped), flush=True)
        raise SystemExit(1)
    else:
        print("Standardized outputs are empty; run `python -m standardize` to rebuild them.")


if __name__ == "__main__":
    main()
