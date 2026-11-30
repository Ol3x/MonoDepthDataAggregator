# MonoDepthDataAggregator

This project is building an open-source workflow for standardizing, inspecting,
curating and aggregating monocular depth datasets. The installable library
includes scalar pinhole geometry, NumPy array validation for the
[draft sample contract](docs/sample-contract-v1.md), and Linux output storage
checks. Dataset conversion, visualization, curation and aggregation are still
under development. The
existing formatter and viewer scripts are reference material with external
dependencies.

## Install and test

From a source checkout, with Mamba installed, create the dedicated Python 3.10
environment, install the project locally and run the synthetic suite.

```bash
mamba env create --file environment.yml
mamba run -n monodepth-data-aggregator python -m pip install --no-build-isolation --no-deps .
mamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v
```

If your installation provides Micromamba, replace `mamba env create` with
`micromamba create` and `mamba run` with `micromamba run`.

The environment installs NumPy for sample validation. The tests need no
dataset or local configuration. The packaging test builds archives in a
temporary directory using the environment's build tools. To check the installed
geometry module, run this from outside the checkout using the same environment.

```bash
mamba run -n monodepth-data-aggregator python -I -c 'from ds_utils.geometry import PinholeIntrinsics; print(f"{PinholeIntrinsics(9, 4, 1.5, 0.5).range_from_z(4.5, 2.5, 6):.3f} m")'
```

Expect `7.000 m` for this off-axis point with a known 6 m axial depth.

## Validate a sample

This synthetic pair of pixels has one valid metric range. Rays are required
across the grid, including at the pixel with missing depth.

```bash
mamba run -n monodepth-data-aggregator python - <<'PY'
import numpy as np

from ds_utils.sample import validate_sample_arrays

arrays = {
    "rgb": np.array([[[1, 0, 0], [0, 0, 1]]], dtype=np.float32),
    "range_m": np.array([[5, np.nan]], dtype=np.float32),
    "rays": np.array([[[0, 0, 1], [0.6, 0, 0.8]]], dtype=np.float32),
    "geometry_valid": np.array([[True, False]]),
}
validate_sample_arrays(**arrays)
print("Sample arrays are valid")
PY
```

Replacing `np.nan` with `0` raises a `ValueError` for `range_m`. See the
[array validation contract](docs/sample-contract-v1.md#array-validation)
for supported fields and the scope of the checks.

## Local dataset paths

Storage configuration is used from the source checkout. Where needed, create a
local `config_local.py` from [the example](config_local.example.py) and set each
dataset's absolute `raw`, `std` and `std_viz` paths. If you have a local
configuration already, keep its existing paths. See the
[NYU Depth V2 investigation](docs/datasets/nyu-depth-v2.md) for release-specific
acquisition information and validation status.

### Check an output volume on Linux

The read-only preflight checks the intended mount and available space before
any output is created. Identify the intended volume independently, then inspect
its known mount point.

```bash
findmnt --mountpoint /path/to/intended/mount --noheadings --nofsroot --output TARGET,SOURCE,FSROOT
```

If this returns no mount, restore the intended device before proceeding. Use
the confirmed values in the example below. Replace the free-space budget with
an estimate in bytes for the planned work.

```bash
mamba run -n monodepth-data-aggregator python - <<'PY'
from config import dataset_paths
from ds_utils.storage import preflight_output

destination = preflight_output(
    dataset_paths["NYU-Depth-V2"]["std"],
    raw_roots=[entry["raw"] for entry in dataset_paths.values()],
    expected_mount="/path/to/intended/mount",
    expected_source="/dev/your-device",
    expected_mount_root="/",  # FSROOT from findmnt
    minimum_free_bytes=1_000_000_000,
)
print(f"Output storage verified for {destination}")
PY
```

Use `std_viz` to check the visualization destination and pass its own
mount values and budget. If a destination is missing, the preflight checks
its closest existing directory and leaves it absent. An unexpected mount,
resolved overlap with a configured raw tree, nested mount under the output,
read-only storage, insufficient permissions or insufficient space raises
`StoragePreflightError`. The overlap check also compares filesystem-relative
paths for Linux bind mounts that report the same device.

The result describes the current mount namespace and free space. Device names
can change between boots. Confirm the source against the intended volume before
using it. Future writers must handle mount or path changes, output child paths,
quota and I/O failures during writes. The legacy scripts do not call this check.
