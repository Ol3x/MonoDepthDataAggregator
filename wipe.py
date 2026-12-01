"""Remove standardized outputs under every configured ``std`` directory.

Run with ``python -m wipe`` from the project's Mamba environment.
"""

from pathlib import Path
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


def _remove_entry(path: Path):
    mode = path.lstat().st_mode
    if stat.S_ISDIR(mode):
        for child in path.iterdir():
            _remove_entry(child)
        path.rmdir()
    else:
        path.unlink()


def main():
    try:
        from config import dataset_paths
    except (ImportError, OSError, ValueError) as exc:
        raise SystemExit(f"Cannot load local dataset configuration: {exc}")
    raw_roots = [entry["raw"] for entry in dataset_paths.values()]
    destinations = [entry["std"] for entry in dataset_paths.values()]
    if not destinations:
        raise SystemExit("No datasets are configured in config_local.py")
    resolved = [path.resolve() for path in destinations]
    if len(set(resolved)) != len(resolved):
        raise SystemExit("Refusing to wipe: multiple datasets share a std directory")
    verified = []
    for destination in destinations:
        mount = _mount_identity(destination)
        preflight_output(
            destination,
            raw_roots=raw_roots,
            expected_mount=mount.target,
            expected_source=mount.source,
            expected_mount_root=mount.root,
            minimum_free_bytes=1,
        )
        verified.append(destination)
    for destination in verified:
        if destination.is_dir():
            for entry in destination.iterdir():
                _remove_entry(entry)
        print(f"Wiped standardized data: {destination}", flush=True)
    print("Standardized outputs are empty; run `python -m standardize` to rebuild them.")


if __name__ == "__main__":
    main()
