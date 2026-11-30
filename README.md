# MonoDepthDataAggregator

This project is building an open-source workflow for standardizing, inspecting,
curating and aggregating monocular depth datasets. The installable library
includes scalar pinhole geometry and NumPy array validation for the
[draft sample contract](docs/sample-contract-v1.md). Dataset conversion,
visualization, curation and aggregation are still under development. The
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
