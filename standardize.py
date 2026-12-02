"""Resume standardization for every currently supported configured dataset.

Run with ``python -m standardize`` from the project's Mamba environment.
"""

from pathlib import Path
import re
import stat
import sys

from ds_utils.sharding import open_sample_catalog, sample_name_for_identity
from ds_utils.storage import (
    StoragePreflightError,
    _mount_for_fd,
    _open_directory,
    _read_mounts,
    preflight_output,
)
from ds_utils.writer import write_sample


_SUPPORTED = {"hypersim", "WMGStereo", "iBims-1", "NYU-Depth-V2"}
# Finish small, already validated releases before the multi-hour catalogs. This
# makes the standard workflow reach complete datasets sooner and remains
# resumable if a later release is interrupted.
_DATASET_ORDER = {"iBims-1": 0, "NYU-Depth-V2": 1, "hypersim": 2, "WMGStereo": 3}
_HYPERSIM_RGB = re.compile(r"scene_(cam_[0-9]{2})_final_hdf5/frame\.([0-9]{4})\.color\.hdf5$")
_MINIMUM_RESERVE = 1_000_000_000


class _FailureTally:
    """Keep batch failures countable without flooding the progress output."""

    def __init__(self):
        self.total = 0
        self.groups = {}

    def add(self, source_id, error):
        self.total += 1
        key = (type(error).__name__, str(error)[:200])
        if key not in self.groups and len(self.groups) >= 20:
            key = ("Other failures", "additional distinct failure messages")
        count, examples = self.groups.get(key, (0, []))
        if len(examples) < 3:
            examples.append(source_id)
        self.groups[key] = (count + 1, examples)

    def report(self, dataset):
        for (error_type, message), (count, examples) in self.groups.items():
            print(
                f"{dataset} failure summary: {count} {error_type}: {message}; "
                f"examples: {', '.join(examples)}",
                flush=True,
            )

    def __bool__(self):
        return self.total > 0


def _report_progress(dataset, done, total, failures):
    successful = done - failures.total
    remaining = total - done
    print(
        f"{dataset}: successful={successful}, failed={failures.total}, "
        f"remaining={remaining} ({done}/{total} scanned)",
        flush=True,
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


def _prepare_std(paths, dataset_paths, reserve=_MINIMUM_RESERVE):
    raw_roots = [entry["raw"] for entry in dataset_paths.values()]
    destination = paths["std"]
    mount = _mount_identity(destination)
    preflight_output(
        destination,
        raw_roots=raw_roots,
        expected_mount=mount.target,
        expected_source=mount.source,
        expected_mount_root=mount.root,
        minimum_free_bytes=reserve,
    )
    destination.mkdir(parents=True, exist_ok=True)
    preflight_output(
        destination,
        raw_roots=raw_roots,
        expected_mount=mount.target,
        expected_source=mount.source,
        expected_mount_root=mount.root,
        minimum_free_bytes=reserve,
    )
    return mount, tuple(raw_roots)


def _publish(paths, raw_roots, mount, metadata, arrays):
    return write_sample(
        paths["std"], raw_roots=raw_roots,
        expected_mount=mount.target, expected_source=mount.source,
        expected_mount_root=mount.root, metadata=metadata, **arrays,
    )


def _set_catalog_complete(root, complete):
    with open_sample_catalog(root) as catalog:
        catalog.execute(
            "INSERT INTO curation_state(key,value) VALUES ('complete',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("1" if complete else "0",),
        )


def _finish_catalog(paths, failures):
    _set_catalog_complete(paths["std"], not bool(failures))


def _begin_catalog(root):
    _set_catalog_complete(root, False)


def _catalog_contains(catalog, root, dataset, release, source_id):
    row = catalog.execute(
        "SELECT relative_path FROM samples WHERE sample_name=?",
        (sample_name_for_identity(dataset, release, source_id),),
    ).fetchone()
    if row is None:
        return False
    try:
        return stat.S_ISREG((root / row[0]).lstat().st_mode)
    except FileNotFoundError:
        return False


def _run_ibims(paths, raw_roots, mount):
    from ds_utils.ibims import CORE, load_frame

    raw = paths["raw"]
    names = (raw / CORE / "imagelist.txt").read_text().split()
    done = 0
    failures = _FailureTally()
    release = "iBims-1 core raw (m1455541)"
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for name in names:
            source_id = (CORE / "rgb" / f"{name}.png").as_posix()
            if _catalog_contains(catalog, paths["std"], "iBims-1", release, source_id):
                done += 1
                continue
            try:
                metadata, arrays = load_frame(raw, name)
            except (OSError, KeyError, ValueError, RuntimeError) as exc:
                failures.add(source_id, exc)
                done += 1
                continue
            _publish(paths, raw_roots, mount, metadata, arrays)
            done += 1
            if done % 10 == 0:
                _report_progress("iBims-1", done, len(names), failures)
    print(f"iBims-1 complete: {done}/{len(names)}", flush=True)
    _finish_catalog(paths, failures)
    if failures:
        failures.report("iBims-1")
        raise RuntimeError(f"iBims-1 has {failures.total} unstandardized source images")


def _run_nyu(paths, raw_roots, mount):
    from ds_utils.nyu import _open_labeled, _text, _load_frame

    done = 0
    failures = _FailureTally()
    release = "NYU Depth V2 labeled (1,449-frame release)"
    _begin_catalog(paths["std"])
    with _open_labeled(paths["raw"]) as (_, _, file), open_sample_catalog(paths["std"]) as catalog:
        for index in range(1449):
            source_id = _text(file, "rawRgbFilenames", index)
            if not _catalog_contains(catalog, paths["std"], "NYU-Depth-V2", release, source_id):
                try:
                    metadata, arrays = _load_frame(file, index)
                except (OSError, KeyError, ValueError, RuntimeError) as exc:
                    failures.add(source_id, exc)
                    done += 1
                    continue
                _publish(paths, raw_roots, mount, metadata, arrays)
            done += 1
            if done % 100 == 0:
                _report_progress("NYU-Depth-V2", done, 1449, failures)
    print(f"NYU-Depth-V2 complete: {done}/1449", flush=True)
    _finish_catalog(paths, failures)
    if failures:
        failures.report("NYU-Depth-V2")
        raise RuntimeError(f"NYU-Depth-V2 has {failures.total} unstandardized source frames")


def _run_wmg(paths, raw_roots, mount):
    from ds_utils.wmg_stereo import _CATEGORIES, _image_paths, load_frame

    raw = paths["raw"].resolve(strict=True)
    selections = _image_paths(raw, _CATEGORIES)
    total = sum(map(len, selections.values()))
    done = 0
    failures = _FailureTally()
    release = "WMGStereo-150k"
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for category in _CATEGORIES:
            for image in selections[category]:
                source_id = image.relative_to(raw).as_posix()
                if not _catalog_contains(catalog, paths["std"], "WMGStereo", release, source_id):
                    try:
                        metadata, arrays = load_frame(raw, image)
                    except (OSError, KeyError, ValueError, RuntimeError) as exc:
                        failures.add(source_id, exc)
                        done += 1
                        continue
                    _publish(paths, raw_roots, mount, metadata, arrays)
                done += 1
                if done % 100 == 0:
                    _report_progress("WMGStereo", done, total, failures)
    print(f"WMGStereo complete: {done}/{total}", flush=True)
    _finish_catalog(paths, failures)
    if failures:
        failures.report("WMGStereo")
        raise RuntimeError(f"WMGStereo has {failures.total} unstandardized source frames")


def _hypersim_jobs(raw):
    image_root = raw / "evermotion_dataset" / "scenes"
    for color in sorted(image_root.rglob("*.color.hdf5")):
        match = _HYPERSIM_RGB.fullmatch(color.relative_to(color.parent.parent).as_posix())
        if match is None:
            continue
        scene = color.parents[2].name
        camera, frame = match.groups()
        yield scene, camera, int(frame)


def _run_hypersim(paths, raw_roots, mount):
    from ds_utils.hypersim import load_frame

    raw = paths["raw"].resolve(strict=True)
    candidates = (
        raw / "contrib" / "mikeroberts3000" / "metadata_camera_parameters.csv",
        raw / "metadata_camera_parameters.csv",
    )
    camera_parameters = next((path for path in candidates if path.is_file()), None)
    jobs = list(_hypersim_jobs(raw))
    total = len(jobs)
    release = "Hypersim public image release (ICCV 2021)"
    done = 0
    failures = _FailureTally()
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for scene, camera, frame in jobs:
            source_id = (Path("evermotion_dataset/scenes") / scene / "images" /
                         f"scene_{camera}_final_hdf5" / f"frame.{frame:04d}.color.hdf5").as_posix()
            if not _catalog_contains(catalog, paths["std"], "hypersim", release, source_id):
                try:
                    metadata, arrays = load_frame(raw, scene, camera, frame,
                                                  camera_parameters=camera_parameters)
                except (OSError, KeyError, ValueError, ImportError, RuntimeError) as exc:
                    failures.add(source_id, exc)
                else:
                    _publish(paths, raw_roots, mount, metadata, arrays)
            done += 1
            if done % 1000 == 0:
                _report_progress("Hypersim", done, total, failures)
    print(f"Hypersim complete: {done}/{total}; failures={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    if failures:
        failures.report("Hypersim")
        raise RuntimeError(f"Hypersim has {failures.total} unstandardized source frames")


def main():
    try:
        from config import dataset_paths
    except (ImportError, OSError, ValueError) as exc:
        raise SystemExit(f"Cannot load local dataset configuration: {exc}")
    if not dataset_paths:
        raise SystemExit("No datasets are configured in config_local.py")

    blockers = []
    supported = []
    for name, paths in dataset_paths.items():
        if not paths["raw"].is_dir():
            blockers.append(f"{name}: raw directory missing ({paths['raw']})")
        elif name not in _SUPPORTED:
            blockers.append(f"{name}: no scientifically validated standardization adapter")
        else:
            supported.append((name, paths))

    supported.sort(key=lambda item: _DATASET_ORDER[item[0]])

    for name, paths in supported:
        try:
            reserve = _MINIMUM_RESERVE
            if name == "WMGStereo":
                from ds_utils.wmg_stereo import _CATEGORIES, _image_paths
                count = sum(map(len, _image_paths(paths["raw"].resolve(strict=True), _CATEGORIES).values()))
                reserve = max(reserve, count * 30_000_000)
            mount, raw_roots = _prepare_std(paths, dataset_paths, reserve)
            print(f"Starting {name} from {paths['raw']}", flush=True)
            if name == "iBims-1": _run_ibims(paths, raw_roots, mount)
            elif name == "NYU-Depth-V2": _run_nyu(paths, raw_roots, mount)
            elif name == "WMGStereo": _run_wmg(paths, raw_roots, mount)
            elif name == "hypersim": _run_hypersim(paths, raw_roots, mount)
        except Exception as exc:
            blockers.append(f"{name}: {type(exc).__name__}: {exc}")
            print(f"{name} stopped: {type(exc).__name__}: {exc}", flush=True)

    if blockers:
        print("Standardization is not complete:", file=sys.stderr)
        for item in blockers:
            print(f"- {item}", file=sys.stderr)
        raise SystemExit(1)
    print("All configured datasets and source files are standardized.")


if __name__ == "__main__":
    main()
