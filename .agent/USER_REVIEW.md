# Human Evaluation and Feedback

This file is maintained jointly by the development agent and the user.

## Latest development session

2026-11-30 — The scalar pinhole geometry API can now be installed and used
outside the source checkout. The new Mamba environment includes the tools for
building and testing it. I verified the install, the example below and all 21
tests in a fresh Micromamba environment using cached conda-forge packages.

Optional manual check from the repository root. The first command is needed
only when creating the environment. The example runs from a temporary working
directory so it imports the installed library.

```bash
mamba env create --file environment.yml
mamba run -n monodepth-data-aggregator python -m pip install --no-build-isolation --no-deps .
mamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v
example_dir=$(mktemp -d)
(
    cd "$example_dir" &&
    mamba run -n monodepth-data-aggregator python -I -c 'from ds_utils.geometry import PinholeIntrinsics; print(f"{PinholeIntrinsics(9, 4, 1.5, 0.5).range_from_z(4.5, 2.5, 6):.3f} m")'
)
rmdir "$example_dir"
```

Expect 21 passing tests and `7.000 m`. With Micromamba, use `micromamba create`
and `micromamba run` in the same commands. The checkout's local storage
configuration stays outside the package. Dataset conversion and the legacy
viewers still need additional dependencies and validation. The sandbox could
neither resolve conda-forge nor write the default home registration/cache files,
so this session used a temporary Micromamba root and cached packages. NumPy and
h5py were absent from that cache. No new feedback questions for this iteration.

## Previous development session — resize calibration

2026-11-30 — Added resize calibration for rectified pinhole images. Scaling width and height independently preserves the ray at corresponding positions, including when resizing a crop. The [sample contract](../docs/sample-contract-v1.md#resize-calibration) defines how the pixel grids correspond.

For an optional manual check, run this from the repository root with Python 3.10 or later.

```bash
python - <<'PY'
from ds_utils.geometry import PinholeIntrinsics

camera = PinholeIntrinsics(fx=9, fy=2, cx=4.5, cy=2.25)
target = camera.cropped(left=3, top=2).resized(
    source_shape=(4, 8), target_shape=(8, 4)
)
distance = target.range_from_z(col=2, row=3, z=6)
point = tuple(round(distance * component, 3) for component in target.ray(2, 3))
print(f"{distance:.3f} m")
print(point)
PY
```

Expect `7.000 m` and `(2.0, 3.0, 6.0)`. The example uses synthetic coordinates. Resampling images, depth and masks and checking their real-data alignment are still pending. No new feedback questions for this iteration.

## Previous development session — canonical pinhole geometry

2026-11-30 — Added a [draft sample contract](../docs/sample-contract-v1.md) and a tested pinhole reference for pixel-center rays, metric range and crop calibration. The [NYU audit](../docs/datasets/nyu-depth-v2.md) documents why labeled depth conversion needs further convention checks and reports a read-only raw-versus-filled depth comparison from three frames.

To reproduce the synthetic example, run this from the repository root with Python 3.10 or later.

```bash
python - <<'PY'
from ds_utils.geometry import PinholeIntrinsics

camera = PinholeIntrinsics(fx=9, fy=4, cx=1.5, cy=0.5)
print(f"{camera.range_from_z(col=4.5, row=2.5, z=6):.3f} m")
print(camera.cropped(left=2, top=1).ray(2.5, 1.5) == camera.ray(4.5, 2.5))
PY
```

Expect `7.000 m` and `True`. This example uses synthetic coordinates and requires no local datasets. Array validation, NYU conversion and visualization are pending. The previously reported storage availability is unchanged.

If you remember how the reference NYU crop `[45:471, 41:601]` was chosen, please record the source or intended region below. The authors' toolbox uses those numbers as one-based inclusive bounds.

## Previous development session — storage configuration

2026-11-30 — Storage configuration recovery and read-only NYU labeled file inspection.

## Improvements to evaluate

Configuration loading now rejects relative paths and standardized or preview destinations that overlap any configured raw dataset, including through symlinks. The seven existing local entries loaded with their original path values. The [NYU Depth V2 page](../docs/datasets/nyu-depth-v2.md) records the labeled file layout and the remaining geometry questions.

## Manual testing instructions

Optional reproduction from the repository root, after configuring `config_local.py` if needed:

```bash
python -m unittest discover -s tests -v
python -c 'import config; print(*config.dataset_paths, sep="\n")'
```

Expect the suite to pass, including nine configuration tests, and one line per configured dataset. The test fixtures create temporary paths and exercise overlap checks without editing local configuration or dataset storage. Runtime mount, write permission and free-space checks remain pending. The reference NYU formatter requires additional dependencies and migration before it can be used.

## Questions for the user

1. Which device is intended to hold the configured `rdr2` data, and which dataset release should the project expect there? The current session could establish neither from the accessible files.

## User feedback

Write answers, bug reports, observations and feature requests here.

## Unresolved issues

- **RDR2.** The configured `raw`, `std` and `std_viz` directories were absent, and their nearest existing ancestors were on the root filesystem. The intended dataset volume could not be confirmed. If the data is already acquired, reconnect and mount its intended device using your normal procedure. Then run `python -c 'from config import dataset_paths; print(dataset_paths["rdr2"]["raw"].is_dir())'` from the repository root. A readable raw directory should produce `True`. If the device is mounted and this still returns `False`, compare the directory with the `raw` entry in `config_local.py`. A verified release is needed before providing acquisition instructions.
- **structured3D and irs.** No entries in `config_local.py`. If already acquired, add `raw`, `std` and `std_viz` absolute paths using `config_local.example.py` as a guide. Point `raw` to the existing dataset root.
- **Other configured datasets.** Hypersim, WMGStereo, iBims-1, NYU-Depth-V2, HAMMER and DIODE had readable raw directories on separate mounts. The configured `std` and `std_viz` directories were absent for all of those except Hypersim. No derived directories were created.

## Resolved feedback

None recorded yet.
