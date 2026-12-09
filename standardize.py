"""Resume standardization for every currently supported configured dataset.

Run with ``python -m standardize`` from the project's Mamba environment.
"""

from pathlib import Path
from hashlib import sha256
from inspect import getsource
from concurrent.futures import Future, ThreadPoolExecutor
from collections import deque
from threading import Lock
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


_SUPPORTED = {"structured3D", "hypersim", "WMGStereo", "iBims-1", "NYU-Depth-V2", "HAMMER", "DIODE", "TartanAir", "irs", "UrbanSyn", "UnrealStereo4K", "vkitti2"}
# Finish small, already validated releases before the multi-hour catalogs. This
# makes the standard workflow reach complete datasets sooner and remains
# resumable if a later release is interrupted.
_DATASET_ORDER = {"iBims-1": 0, "NYU-Depth-V2": 1, "HAMMER": 2, "DIODE": 3, "irs": 4, "UrbanSyn": 5, "UnrealStereo4K": 6, "vkitti2": 7, "TartanAir": 8, "structured3D": 9, "hypersim": 10, "WMGStereo": 11}
_HYPERSIM_RGB = re.compile(r"scene_(cam_[0-9]{2})_final_hdf5/frame\.([0-9]{4})\.color\.hdf5$")
_MINIMUM_RESERVE = 1_000_000_000
_STANDARDIZE_WORKERS = 8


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
    adapters = {
        "iBims-1": ("ibims.py", "_run_ibims"),
        "NYU-Depth-V2": ("nyu.py", "_run_nyu"),
        "WMGStereo": ("wmg_stereo.py", "_run_wmg"),
        "hypersim": ("hypersim.py", "_run_hypersim"),
        "HAMMER": ("hammer.py", "_run_hammer"),
        "DIODE": ("diode.py", "_run_diode"),
        "TartanAir": ("tartanair.py", "_run_tartanair"),
        "structured3D": ("structured3d.py", "_run_structured3d"),
        "irs": ("irs.py", "_run_irs"),
        "UrbanSyn": ("urbansyn.py", "_run_urbansyn"),
        "UnrealStereo4K": ("unrealstereo4k.py", "_run_unrealstereo4k"),
        "vkitti2": ("vkitti2.py", "_run_vkitti2"),
    }
    adapter, runner = adapters[dataset]
    root = Path(__file__).parent
    digest = sha256()
    for path in (root / "ds_utils" / adapter,
                 root / "ds_utils" / "writer.py", root / "ds_utils" / "sample.py",
                 root / "ds_utils" / "geometry.py", root / "ds_utils" / "storage.py",
                 root / "ds_utils" / "curation_catalog.py", root / "ds_utils" / "sharding.py", root / "ds_utils" / "support.py"):
        digest.update(path.name.encode("utf-8"))
        digest.update(path.read_bytes())
    # Hash only the selected dataset pipeline and shared publication helpers.
    # CLI dispatch, progress reporting and other dataset integrations must not
    # obsolete this dataset's already-published samples.
    functions = [globals()[name] for name in (
        runner, "_prepare_std", "_publish", "_record_if_changed",
        "_publish_and_track", "_failure_state", "_record",
        "_parallel_publish_one", "_run_parallel_samples",
        "_finish_catalog", "_set_catalog_complete", "_begin_catalog",
        "_catalog_contains", "_discard_changed_inventory",
    )]
    if dataset == "hypersim":
        functions.append(_hypersim_jobs)
    for function in functions:
        digest.update(function.__name__.encode("utf-8"))
        digest.update(getsource(function).encode("utf-8"))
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
    # Any source candidate that cannot be published is an error outcome.
    return "failed"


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


def _parallel_publish_one(paths, raw_roots, mount, dataset, release, source_id,
                          generation, loader, load_args):
    """Convert and atomically publish one independent source sample."""
    try:
        metadata, arrays = loader(*load_args)
        _publish(paths, raw_roots, mount, metadata, arrays, "standardized-supported")
    except Exception as exc:
        _record(paths["std"], dataset, release, source_id, "failed", generation, exc)
        return exc
    return None


def _run_parallel_samples(paths, raw_roots, mount, dataset, release, generation,
                          catalog, sample_jobs, loader, total, failures,
                          progress_every, display_name=None):
    """Publish bounded concurrent work while keeping catalog state authoritative.

    Source jobs are consumed in inventory order and only a small fixed number
    can be in flight. Catalog registration remains part of each archive's
    publication transaction, so curate observes each completed sample at once.
    """
    display_name = display_name or dataset
    done = 0
    pending = deque()
    max_in_flight = _STANDARDIZE_WORKERS * 2

    def completed(source_id, future):
        nonlocal done
        error = future.result()
        if error is not None:
            failures.add(source_id, error)
        done += 1
        if progress_every and done % progress_every == 0:
            _report_progress(display_name, done, total, failures)

    with ThreadPoolExecutor(max_workers=_STANDARDIZE_WORKERS,
                            thread_name_prefix="standardize") as executor:
        for source_id, load_args in sample_jobs:
            if _catalog_contains(catalog, paths["std"], dataset, release, source_id):
                _record_if_changed(catalog, paths["std"], dataset, release, source_id,
                                   "standardized-supported", generation)
                future = Future()
                future.set_result(None)
            else:
                future = executor.submit(
                    _parallel_publish_one, paths, raw_roots, mount, dataset, release,
                    source_id, generation, loader, load_args,
                )
            pending.append((source_id, future))
            if len(pending) >= max_in_flight:
                completed(*pending.popleft())
        while pending:
            completed(*pending.popleft())
    return done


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


def _run_ibims(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.ibims import CORE, load_frame

    raw = paths["raw"]
    names = list(dict.fromkeys((raw / CORE / "imagelist.txt").read_text().split()))
    done = 0
    failures = _FailureTally()
    release = "iBims-1 core raw (m1455541)"
    cohort = {(release, (CORE / "rgb" / f"{name}.png").as_posix()) for name in names}
    source_samples = sorted(cohort)
    selected_names = names if limit is None else names[:limit]
    implementation = _implementation_fingerprint("iBims-1")
    _discard_changed_inventory("iBims-1", paths, dataset_paths or {"iBims-1": paths},
                               source_samples, implementation)
    generation = begin_source_run(
        paths["std"], "iBims-1", len(names), implementation, source_samples,
    )
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        for name in selected_names:
            source_id = (CORE / "rgb" / f"{name}.png").as_posix()
            support = "standardized-supported"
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


def _run_nyu(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.nyu import _open_labeled, _text, _load_frame

    done = 0
    failures = _FailureTally()
    release = "NYU Depth V2 labeled (1,449-frame release)"
    with _open_labeled(paths["raw"]) as (_, _, file):
        source_ids = [_text(file, "rawRgbFilenames", index) for index in range(1449)]
        source_samples = list(dict.fromkeys((release, source_id) for source_id in source_ids))
        selected_indices = range(min(len(source_ids), limit)) if limit is not None else range(1449)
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
            for index in selected_indices:
                source_id = source_ids[index]
                support = "standardized-supported"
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


def _run_wmg(paths, raw_roots, mount, dataset_paths=None, limit=None):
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
    selected = source_samples if limit is None else source_samples[:limit]
    selected_ids = {source_id for _, source_id in selected}
    implementation = _implementation_fingerprint("WMGStereo")
    _discard_changed_inventory("WMGStereo", paths, dataset_paths or {"WMGStereo": paths},
                               source_samples, implementation)
    generation = begin_source_run(
        paths["std"], "WMGStereo", total, implementation, source_samples,
    )
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        jobs = (
            (image.relative_to(raw).as_posix(), (raw, image))
            for category in _CATEGORIES for image in selections[category]
            if image.relative_to(raw).as_posix() in selected_ids
        )
        done = _run_parallel_samples(
            paths, raw_roots, mount, "WMGStereo", release, generation, catalog,
            jobs, load_frame, total, failures, progress_every=100,
        )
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


def _run_hypersim(paths, raw_roots, mount, dataset_paths=None, limit=None):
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
    if limit is not None:
        jobs = jobs[:limit]
    implementation = _implementation_fingerprint("hypersim")
    _discard_changed_inventory("hypersim", paths, dataset_paths or {"hypersim": paths},
                               source_samples, implementation)
    generation = begin_source_run(
        paths["std"], "hypersim", total, implementation, source_samples,
    )
    _begin_catalog(paths["std"])
    with open_sample_catalog(paths["std"]) as catalog:
        def sample_jobs():
            for scene, camera, frame in jobs:
                source_id = (Path("evermotion_dataset/scenes") / scene / "images" /
                             f"scene_{camera}_final_hdf5" / f"frame.{frame:04d}.color.hdf5").as_posix()
                yield source_id, (raw, scene, camera, frame)

        def load_hypersim_frame(root, scene, camera, frame):
            return load_frame(root, scene, camera, frame,
                              camera_parameters=camera_parameters)

        done = _run_parallel_samples(
            paths, raw_roots, mount, "hypersim", release, generation, catalog,
            sample_jobs(), load_hypersim_frame, total, failures,
            progress_every=1000, display_name="Hypersim",
        )
    print(f"Hypersim processed={done}/{total}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "hypersim", generation)
    if failures:
        failures.report("Hypersim")
        raise RuntimeError(f"Hypersim has {failures.total} unstandardized source frames")


def _run_hammer(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.hammer import _index, load_frame

    raw, names = _index(paths["raw"])
    source_samples = [("Local MoGe-formatted HAMMER subset", (Path(name) / "image.jpg").as_posix())
                      for name in names]
    implementation = _implementation_fingerprint("HAMMER")
    _discard_changed_inventory("HAMMER", paths, dataset_paths or {"HAMMER": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "HAMMER", len(source_samples), implementation, source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        jobs = (
            ((Path(name) / "image.jpg").as_posix(), (raw, name))
            for name in names[:count]
        )
        _run_parallel_samples(
            paths, raw_roots, mount, "HAMMER", source_samples[0][0], generation,
            catalog, jobs, load_frame, len(names), failures, progress_every=10,
        )
    print(f"HAMMER processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "HAMMER", generation)
    if failures:
        failures.report("HAMMER")
        raise RuntimeError(f"HAMMER has {failures.total} unstandardized source samples")


def _run_diode(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.diode import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "DIODE local depth release"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("DIODE")
    _discard_changed_inventory("DIODE", paths, dataset_paths or {"DIODE": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "DIODE", len(source_samples), implementation, source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        _run_parallel_samples(
            paths, raw_roots, mount, "DIODE", release, generation, catalog,
            ((source_id, (raw, source_id)) for source_id in names[:count]),
            load_frame, len(names), failures, progress_every=100,
        )
    print(f"DIODE processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "DIODE", generation)
    if failures:
        failures.report("DIODE")
        raise RuntimeError(f"DIODE has {failures.total} unstandardized source samples")


def _run_tartanair(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from numpy import loadtxt
    from ds_utils.tartanair import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "TartanAir V1"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("TartanAir")
    _discard_changed_inventory("TartanAir", paths, dataset_paths or {"TartanAir": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "TartanAir", len(source_samples), implementation, source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    pose_cache = {}
    pose_lock = Lock()

    def load_tartanair_frame(root, source_id):
        trajectory = Path(source_id).parent.parent.as_posix()
        with pose_lock:
            if trajectory not in pose_cache:
                pose_cache[trajectory] = loadtxt(raw / trajectory / "pose_left.txt", dtype=float)
            pose = pose_cache[trajectory][int(Path(source_id).name[:6])]
        return load_frame(root, source_id, pose=pose)

    with open_sample_catalog(paths["std"]) as catalog:
        jobs = ((source_id, (raw, source_id)) for source_id in names[:count])
        _run_parallel_samples(
            paths, raw_roots, mount, "TartanAir", release, generation, catalog,
            jobs, load_tartanair_frame,
            len(names), failures, progress_every=10,
        )
    print(f"TartanAir processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "TartanAir", generation)
    if failures:
        failures.report("TartanAir")
        raise RuntimeError(f"TartanAir has {failures.total} unstandardized source samples")


def _run_structured3d(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.structured3d import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "Structured3D perspective full"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("structured3D")
    _discard_changed_inventory("structured3D", paths, dataset_paths or {"structured3D": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "structured3D", len(source_samples), implementation, source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        _run_parallel_samples(
            paths, raw_roots, mount, "structured3D", release, generation, catalog,
            ((source_id, (raw, source_id)) for source_id in names[:count]),
            load_frame, len(names), failures, progress_every=10,
        )
    print(f"structured3D processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "structured3D", generation)
    if failures:
        failures.report("structured3D")
        raise RuntimeError(f"structured3D has {failures.total} unstandardized source samples")


def _run_irs(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.irs import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "IRS"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("irs")
    _discard_changed_inventory("irs", paths, dataset_paths or {"irs": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "irs", len(source_samples), implementation, source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        _run_parallel_samples(
            paths, raw_roots, mount, "irs", release, generation, catalog,
            ((source_id, (raw, source_id)) for source_id in names[:count]),
            load_frame, len(names), failures, progress_every=10,
        )
    print(f"irs processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "irs", generation)
    if failures:
        failures.report("irs")
        raise RuntimeError(f"irs has {failures.total} unstandardized source samples")


def _run_urbansyn(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.urbansyn import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "UrbanSyn public release"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("UrbanSyn")
    _discard_changed_inventory("UrbanSyn", paths, dataset_paths or {"UrbanSyn": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "UrbanSyn", len(source_samples), implementation,
                                  source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        _run_parallel_samples(
            paths, raw_roots, mount, "UrbanSyn", release, generation, catalog,
            ((source_id, (raw, source_id)) for source_id in names[:count]),
            load_frame, len(names), failures, progress_every=100,
        )
    print(f"UrbanSyn processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "UrbanSyn", generation)
    if failures:
        failures.report("UrbanSyn")
        raise RuntimeError(f"UrbanSyn has {failures.total} unstandardized source samples")


def _run_unrealstereo4k(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.unrealstereo4k import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "UnrealStereo4K-Q"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("UnrealStereo4K")
    _discard_changed_inventory("UnrealStereo4K", paths, dataset_paths or {"UnrealStereo4K": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "UnrealStereo4K", len(source_samples), implementation,
                                  source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        _run_parallel_samples(
            paths, raw_roots, mount, "UnrealStereo4K", release, generation, catalog,
            ((source_id, (raw, source_id)) for source_id in names[:count]),
            load_frame, len(names), failures, progress_every=100,
        )
    print(f"UnrealStereo4K processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "UnrealStereo4K", generation)
    if failures:
        failures.report("UnrealStereo4K")
        raise RuntimeError(f"UnrealStereo4K has {failures.total} unstandardized source samples")


def _run_vkitti2(paths, raw_roots, mount, dataset_paths=None, limit=None):
    from ds_utils.vkitti2 import _index, load_frame

    raw, names = _index(paths["raw"])
    release = "Virtual KITTI 2"
    source_samples = [(release, name) for name in names]
    implementation = _implementation_fingerprint("vkitti2")
    _discard_changed_inventory("vkitti2", paths, dataset_paths or {"vkitti2": paths},
                               source_samples, implementation)
    generation = begin_source_run(paths["std"], "vkitti2", len(source_samples), implementation,
                                  source_samples)
    _begin_catalog(paths["std"])
    failures = _FailureTally()
    count = min(len(names), limit) if limit is not None else len(names)
    with open_sample_catalog(paths["std"]) as catalog:
        _run_parallel_samples(
            paths, raw_roots, mount, "vkitti2", release, generation, catalog,
            ((source_id, (raw, source_id)) for source_id in names[:count]),
            load_frame, len(names), failures, progress_every=500,
        )
    print(f"vkitti2 processed={count}/{len(names)}; failed={failures.total}", flush=True)
    _finish_catalog(paths, failures)
    finish_source_run(paths["std"], "vkitti2", generation)
    if failures:
        failures.report("vkitti2")
        raise RuntimeError(f"vkitti2 has {failures.total} unstandardized source samples")


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None,
                        help="process at most this many source samples per dataset")
    parser.add_argument("--dataset", action="append", dest="datasets",
                        help="process only this configured dataset (repeat to select multiple)")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be a positive integer")
    try:
        from config import dataset_paths
    except (ImportError, OSError, ValueError) as exc:
        raise SystemExit(f"Cannot load local dataset configuration: {exc}")
    if not dataset_paths:
        raise SystemExit("No datasets are configured in config_local.py")

    selected_paths = {name: paths for name, paths in dataset_paths.items()
                      if not args.datasets or name in args.datasets}
    missing_selection = set(args.datasets or ()) - set(dataset_paths)
    if missing_selection:
        parser.error("dataset is not configured: " + ", ".join(sorted(missing_selection)))
    blockers = []
    supported = []
    for name, paths in selected_paths.items():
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
                reserve = max(reserve, count * 16_000_000)
            elif name == "TartanAir":
                from ds_utils.tartanair import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 6_000_000)
            elif name == "structured3D":
                from ds_utils.structured3d import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 16_000_000)
            elif name == "hypersim":
                count = len(list(_hypersim_jobs(paths["raw"])))
                reserve = max(reserve, count * 16_000_000)
            elif name == "HAMMER":
                from ds_utils.hammer import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 35_000_000)
            elif name == "DIODE":
                from ds_utils.diode import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 16_000_000)
            elif name == "irs":
                from ds_utils.irs import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 10_000_000)
            elif name == "UrbanSyn":
                from ds_utils.urbansyn import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 16_000_000)
            elif name == "UnrealStereo4K":
                from ds_utils.unrealstereo4k import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 5_000_000)
            elif name == "vkitti2":
                from ds_utils.vkitti2 import _index
                count = len(_index(paths["raw"])[1])
                reserve = max(reserve, count * 5_000_000)
            mount, raw_roots = _prepare_std(paths, selected_paths, reserve)
            print(f"Starting {name} from {paths['raw']}", flush=True)
            if name == "iBims-1": _run_ibims(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "NYU-Depth-V2": _run_nyu(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "WMGStereo": _run_wmg(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "hypersim": _run_hypersim(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "HAMMER": _run_hammer(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "DIODE": _run_diode(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "TartanAir": _run_tartanair(paths, raw_roots, mount, dataset_paths, args.limit)
            elif name == "structured3D": _run_structured3d(paths, raw_roots, mount, selected_paths, args.limit)
            elif name == "irs": _run_irs(paths, raw_roots, mount, selected_paths, args.limit)
            elif name == "UrbanSyn": _run_urbansyn(paths, raw_roots, mount, selected_paths, args.limit)
            elif name == "UnrealStereo4K": _run_unrealstereo4k(paths, raw_roots, mount, selected_paths, args.limit)
            elif name == "vkitti2": _run_vkitti2(paths, raw_roots, mount, selected_paths, args.limit)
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
