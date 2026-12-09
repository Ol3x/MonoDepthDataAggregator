"""Validated real-data cohorts used to mark samples supported at publication."""

from pathlib import Path
import random


def validated_cohort(dataset, paths, *, inventory=None):
    """Return source identities covered by the documented adapter audits."""
    if dataset == "NYU-Depth-V2":
        from .nyu import _open_labeled, _text
        release = "NYU Depth V2 labeled (1,449-frame release)"
        with _open_labeled(paths["raw"]) as (_, _, file):
            return {(release, _text(file, "rawRgbFilenames", i)) for i in range(1449)}
    if dataset == "iBims-1":
        from .ibims import CORE
        release = "iBims-1 core raw (m1455541)"
        names = (Path(paths["raw"]) / CORE / "imagelist.txt").read_text().split()
        return {(release, (CORE / "rgb" / f"{name}.png").as_posix()) for name in names}
    if dataset == "WMGStereo":
        from .wmg_stereo import _CATEGORIES, _image_paths
        raw = Path(paths["raw"]).resolve(strict=True)
        selections = inventory if inventory is not None else _image_paths(raw, _CATEGORIES)
        rng = random.Random(42)
        cohort = set()
        for category in _CATEGORIES:
            ordered = list(selections[category])
            rng.shuffle(ordered)
            cohort.update(
                ("WMGStereo-150k", image.relative_to(raw).as_posix())
                for image in ordered[:100]
            )
        return cohort
    if dataset == "hypersim":
        from standardize import _hypersim_jobs
        cohort = set()
        release = "Hypersim public image release (ICCV 2021)"
        jobs = inventory if inventory is not None else _hypersim_jobs(Path(paths["raw"]))
        for scene, camera, frame in jobs:
            if not (
                (scene == "ai_001_001" and camera == "cam_00" and frame not in (36, 39, 61))
                or (scene, camera, frame) in {
                    ("ai_001_002", "cam_00", 9), ("ai_001_003", "cam_00", 36)
                }
            ):
                continue
            source_id = (Path("evermotion_dataset/scenes") / scene / "images" /
                         f"scene_{camera}_final_hdf5" / f"frame.{frame:04d}.color.hdf5").as_posix()
            cohort.add((release, source_id))
        return cohort
    return set()
