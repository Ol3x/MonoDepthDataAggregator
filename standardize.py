"""Resume standardization for every currently supported configured dataset.

Run with ``python -m standardize`` from the project's Mamba environment.
"""

from pathlib import Path
from hashlib import sha256
import re
import stat
import sys

from ds_utils.sharding import (
    begin_source_run, finish_source_run, open_sample_catalog,
    read_dataset_kpi, record_source_state, sample_name_for_identity,
    source_inventory_digest,
)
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


def _publish(paths, raw_roots, mount, metadata, arrays, support_status):
    return write_sample(
        paths["std"], raw_roots=raw_roots,
        expected_mount=mount.target, expected_source=mount.source,
        expected_mount_root=mount.root, metadata=metadata,
        support_status=support_status, **arrays,
    )


def _implementation_fingerprint(dataset):
    adapter = {
        "iBims-1": "ibims.py", "NYU-Depth-V2": "nyu.py",
        "WMGStereo": "wmg_stereo.py", "hypersim": "hypersim.py",
    }[dataset]
    root = Path(__file__).parent
    digest = sha256()
    for path in (Path(__file__), root / "ds_utils" / adapter,
                 root / "ds_utils" / "writer.py", root / "ds_utils" / "sample.py",
                 root / "ds_utils" / "geometry.py", root / "ds_utils" / "storage.py",
                 root / "ds_utils" / "support.py"):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _discard_obsolete_outputs(dataset, paths, dataset_paths):
    destination = Path(paths["std"])
    if not destination.is_dir():
        return
    implementation = _implementation_fingerprint(dataset)
    catalog_path = destination / ".sample-catalog.sqlite3"
    if not catalog_path.is_file():
        return
    try:
        with open_sample_catalog(destination, recover=False) as catalog:
            sample_count = catalog.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
            state_count = catalog.execute("SELECT COUNT(*) FROM source_state").fetchone()[0]
            row = catalog.execute(
                "SELECT implementation FROM dataset_state WHERE dataset=?", (dataset,)
            ).fetchone()
    except Exception:
        # A catalog that cannot establish provenance cannot prove that its
        # output matches the current conversion implementation.
        sample_count, state_count, row = 1, 1, None
    previous = row[0] if row else ""
    if (sample_count or state_count) and previous != implementation:
        from wipe import wipe_dataset
        print(f"{dataset}: standardized outputs are obsolete; clearing before regeneration", flush=True)
        wipe_dataset(paths, dataset_paths, implementation=implementation)


def _discard_changed_inventory(dataset, paths, dataset_paths, source_samples, implementation):
    state = read_dataset_kpi(paths["std"], dataset)
    if state is None:
        return
    previous = state["pending_source_digest"] or state["source_digest"]
    current = source_inventory_digest(dataset, source_samples)
    with open_sample_catalog(paths["std"], recover=False) as catalog:
        sample_count = catalog.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
    if sample_count and (not previous or previous != current):
        from wipe import wipe_dataset
        reason = "source inventory changed" if previous else "source inventory fingerprint is missing"
        print(f"{dataset}: {reason}; clearing stale outputs before regeneration", flush=True)
        wipe_dataset(paths, dataset_paths, implementation=implementation)


def _failure_state(error):
    # Adapter ValueErrors represent data or geometry that violates the
    # adapter's supported domain; I/O and runtime failures remain retryable.
    return "unsupported" if isinstance(error, (ValueError, KeyError)) else "failed"


def _record(root, dataset, release, source_id, status, generation, error=None):
    record_source_state(root, dataset, release, source_id, status,
                        message="" if error is None else f"{type(error).__name__}: {error}",
                        generation=generation)


def _record_if_changed(catalog, root, dataset, release, source_id, status,
                       generation, error=None):
    message = "" if error is None else f"{type(error).__name__}: {error}"[:1000]
    name = sample_name_for_identity(dataset, release, source_id)
    row = catalog.execute(
        "SELECT status,message FROM source_state WHERE sample_name=?", (name,)
    ).fetchone()
    if row == (status, message):
        return
    _record(root, dataset, release, source_id, status, generation, error)


def _publish_and_track(paths, raw_roots, mount, metadata, arrays, support_status,
                       dataset, release, source_id, generation, failures, catalog):
    try:
        _publish(paths, raw_roots, mount, metadata, arrays, support_status)
    except Exception as exc:
        failures.add(source_id, exc)
        _record_if_changed(catalog, paths["std"], dataset, release, source_id,
                           _failure_state(exc), generation, exc)
        return False
    return True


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


def _run_ibims(paths, raw_roots, mount, dataset_paths=None):
    from ds_utils.ibims import CORE, load_frame

    raw = paths["raw"]
    names = list(dict.fromkeys((raw / CORE / "imagelist.txt").read_text().split()))
    done = 0
    failures = _FailureTally()
    release = "iBims-1 core raw (m1455541)"
    cohort = {(release, (CORE / "rgb" / f"{name}.png").as_posix()) for name in names}
    source_samples = sorted(cohort)
    implementation = _implementation_fingerprint("iBims-1")
    _discard_changed_inventory("iBims-1", paths, dataset_paths or {"iBims-1": paths},
                               source_samples, implementation)
    generation = begin_source_run(
        paths["std"], "iBims-1", len(names), implementation, source_samples,
    )
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for name in names:
            source_id = (CORE / "rgb" / f"{name}.png").as_posix()
            support = "supported" if (release, source_id) in cohort else "unverified"
            if _catalog_contains(catalog, paths["std"], "iBims-1", release, source_id):
                _record_if_changed(catalog, paths["std"], "iBims-1", release, source_id, support, generation)
                done += 1
                continue
            try:
                metadata, arrays = load_frame(raw, name)
            except (OSError, KeyError, ValueError, RuntimeError) as exc:
                failures.add(source_id, exc)
                _record_if_changed(catalog, paths["std"], "iBims-1", release, source_id, _failure_state(exc), generation, exc)
                done += 1
                continue
            if not _publish_and_track(paths, raw_roots, mount, metadata, arrays, support,
                                      "iBims-1", release, source_id, generation, failures, catalog):
                done += 1
                continue
            done += 1
            if done % 10 == 0:
                _report_progress("iBims-1", done, len(names), failures)
    print(f"iBims-1 processed={done}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "iBims-1", generation)
    if failures:
        failures.report("iBims-1")
        raise RuntimeError(f"iBims-1 has {failures.total} unstandardized source images")


def _run_nyu(paths, raw_roots, mount, dataset_paths=None):
    from ds_utils.nyu import _open_labeled, _text, _load_frame

    done = 0
    failures = _FailureTally()
    release = "NYU Depth V2 labeled (1,449-frame release)"
    with _open_labeled(paths["raw"]) as (_, _, file):
        source_ids = [_text(file, "rawRgbFilenames", index) for index in range(1449)]
        source_samples = list(dict.fromkeys((release, source_id) for source_id in source_ids))
        implementation = _implementation_fingerprint("NYU-Depth-V2")
        _discard_changed_inventory(
            "NYU-Depth-V2", paths, dataset_paths or {"NYU-Depth-V2": paths},
            source_samples, implementation,
        )
        generation = begin_source_run(
            paths["std"], "NYU-Depth-V2", len(source_samples), implementation,
            source_samples,
        )
        _begin_catalog(paths["std"])
        with open_sample_catalog(paths["std"]) as catalog:
            for index in range(1449):
                source_id = source_ids[index]
                support = "supported"
                if not _catalog_contains(catalog, paths["std"], "NYU-Depth-V2", release, source_id):
                    try:
                        metadata, arrays = _load_frame(file, index)
                    except (OSError, KeyError, ValueError, RuntimeError) as exc:
                        failures.add(source_id, exc)
                        _record_if_changed(catalog, paths["std"], "NYU-Depth-V2", release, source_id, _failure_state(exc), generation, exc)
                        done += 1
                        continue
                    if not _publish_and_track(paths, raw_roots, mount, metadata, arrays, support,
                                              "NYU-Depth-V2", release, source_id, generation, failures, catalog):
                        done += 1
                        continue
                else:
                    _record_if_changed(catalog, paths["std"], "NYU-Depth-V2", release, source_id, support, generation)
                done += 1
                if done % 100 == 0:
                    _report_progress("NYU-Depth-V2", done, 1449, failures)
    print(f"NYU-Depth-V2 processed={done}/1449; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "NYU-Depth-V2", generation)
    if failures:
        failures.report("NYU-Depth-V2")
        raise RuntimeError(f"NYU-Depth-V2 has {failures.total} unstandardized source frames")


def _run_wmg(paths, raw_roots, mount, dataset_paths=None):
    from ds_utils.wmg_stereo import _CATEGORIES, _image_paths, load_frame

    raw = paths["raw"].resolve(strict=True)
    selections = _image_paths(raw, _CATEGORIES)
    total = sum(map(len, selections.values()))
    done = 0
    failures = _FailureTally()
    release = "WMGStereo-150k"
    from ds_utils.support import validated_cohort
    cohort = validated_cohort("WMGStereo", paths, inventory=selections)
    source_samples = [(release, image.relative_to(raw).as_posix())
                      for category in _CATEGORIES for image in selections[category]]
    implementation = _implementation_fingerprint("WMGStereo")
    _discard_changed_inventory("WMGStereo", paths, dataset_paths or {"WMGStereo": paths},
                               source_samples, implementation)
    generation = begin_source_run(
        paths["std"], "WMGStereo", total, implementation, source_samples,
    )
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for category in _CATEGORIES:
            for image in selections[category]:
                source_id = image.relative_to(raw).as_posix()
                support = "supported" if (release, source_id) in cohort else "unverified"
                if not _catalog_contains(catalog, paths["std"], "WMGStereo", release, source_id):
                    try:
                        metadata, arrays = load_frame(raw, image)
                    except (OSError, KeyError, ValueError, RuntimeError) as exc:
                        failures.add(source_id, exc)
                        _record_if_changed(catalog, paths["std"], "WMGStereo", release, source_id, _failure_state(exc), generation, exc)
                        done += 1
                        continue
                    if not _publish_and_track(paths, raw_roots, mount, metadata, arrays, support,
                                              "WMGStereo", release, source_id, generation, failures, catalog):
                        done += 1
                        continue
                else:
                    _record_if_changed(catalog, paths["std"], "WMGStereo", release, source_id, support, generation)
                done += 1
                if done % 100 == 0:
                    _report_progress("WMGStereo", done, total, failures)
    print(f"WMGStereo processed={done}/{total}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "WMGStereo", generation)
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


def _run_hypersim(paths, raw_roots, mount, dataset_paths=None):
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
    from ds_utils.support import validated_cohort
    cohort = validated_cohort("hypersim", paths, inventory=jobs)
    source_samples = [
        (release, (Path("evermotion_dataset/scenes") / scene / "images" /
                   f"scene_{camera}_final_hdf5" / f"frame.{frame:04d}.color.hdf5").as_posix())
        for scene, camera, frame in jobs
    ]
    implementation = _implementation_fingerprint("hypersim")
    _discard_changed_inventory("hypersim", paths, dataset_paths or {"hypersim": paths},
                               source_samples, implementation)
    generation = begin_source_run(
        paths["std"], "hypersim", total, implementation, source_samples,
    )
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for scene, camera, frame in jobs:
            source_id = (Path("evermotion_dataset/scenes") / scene / "images" /
                         f"scene_{camera}_final_hdf5" / f"frame.{frame:04d}.color.hdf5").as_posix()
            support = "supported" if (release, source_id) in cohort else "unverified"
            if not _catalog_contains(catalog, paths["std"], "hypersim", release, source_id):
                try:
                    metadata, arrays = load_frame(raw, scene, camera, frame,
                                                  camera_parameters=camera_parameters)
                except (OSError, KeyError, ValueError, ImportError, RuntimeError) as exc:
                    failures.add(source_id, exc)
                    _record_if_changed(catalog, paths["std"], "hypersim", release, source_id, _failure_state(exc), generation, exc)
                else:
                    _publish_and_track(paths, raw_roots, mount, metadata, arrays, support,
                                       "hypersim", release, source_id, generation, failures, catalog)
            else:
                _record_if_changed(catalog, paths["std"], "hypersim", release, source_id, support, generation)
            done += 1
            if done % 1000 == 0:
                _report_progress("Hypersim", done, total, failures)
    print(f"Hypersim processed={done}/{total}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "hypersim", generation)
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
            _discard_obsolete_outputs(name, paths, dataset_paths)
            reserve = _MINIMUM_RESERVE
            if name == "WMGStereo":
                from ds_utils.wmg_stereo import _CATEGORIES, _image_paths
                count = sum(map(len, _image_paths(paths["raw"].resolve(strict=True), _CATEGORIES).values()))
                reserve = max(reserve, count * 30_000_000)
            mount, raw_roots = _prepare_std(paths, dataset_paths, reserve)
            print(f"Starting {name} from {paths['raw']}", flush=True)
            if name == "iBims-1": _run_ibims(paths, raw_roots, mount, dataset_paths)
            elif name == "NYU-Depth-V2": _run_nyu(paths, raw_roots, mount, dataset_paths)
            elif name == "WMGStereo": _run_wmg(paths, raw_roots, mount, dataset_paths)
            elif name == "hypersim": _run_hypersim(paths, raw_roots, mount, dataset_paths)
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
