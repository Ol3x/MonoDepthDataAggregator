# MonoDepthDataAggregator

This project is building an open-source workflow for standardizing, inspecting,
curating and aggregating monocular depth datasets. The installable library
validates and writes central-camera samples described by the
[draft sample contract](docs/sample-contract-v1.md). It also includes a
specialized scalar utility for rectified pinhole cameras. The Hypersim
workflow below accepts explicit frame numbers. Curation and aggregation are
still under development. The older formatter and viewer scripts are reference
material.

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
temporary directory using the environment's build tools, installs the resulting
wheel there, and imports its public modules from outside the checkout. To check the installed
geometry module, run this from outside the checkout using the same environment.

```bash
mamba run -n monodepth-data-aggregator python -I -c 'from ds_utils.geometry import PinholeIntrinsics; print(f"{PinholeIntrinsics(9, 4, 1.5, 0.5).range_from_z(4.5, 2.5, 6):.3f} m")'
```

Expect `7.000 m` for this off-axis point with a known 6 m axial depth.

## Convert and inspect one Hypersim frame

From the source checkout, configure Hypersim's `raw`, `std` and `std_viz`
paths in `config_local.py`. For an existing project environment, install the
adapter and viewer dependencies with
`mamba run -n monodepth-data-aggregator python -m pip install '.[hypersim,preview]'`.

Read and check the frame without writing, then launch the viewer on a desktop
with an interactive Matplotlib backend.

```bash
mamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_001 cam_00 0 --check-only --preview
```

For a frame with unrendered pixels, manually save the authors'
[camera parameter CSV](https://github.com/apple-aiml-research/ml-hypersim/blob/main/contrib/mikeroberts3000/metadata_camera_parameters.csv)
locally and pass `--camera-parameters /path/to/metadata_camera_parameters.csv`.
For example, `ai_001_003 cam_00 0` has 35,345 unrendered pixels. These pixels
retain their calibrated directions and have missing range.

For publication, confirm the configured `std` path already exists on the
intended writable filesystem. Use `findmnt -n --nofsroot -T "$std" -o TARGET,SOURCE,FSROOT`
with that path, and verify that the reported mount and source are the intended
volume. Pass its confirmed values as shown below.

```bash
mamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_001 cam_00 0 \
    --expected-mount "$target" --expected-source "$source" --expected-mount-root "$fsroot" --preview
```

The command prints the archive path and previews its RGB, metric range and
colored point cloud. The point cloud can be rotated with the mouse. The
viewer renders in memory. Repeating publication with identical content
returns the same archive. See the [Hypersim release notes and validation
scope](docs/datasets/hypersim.md).

To reopen an existing archive on a desktop with an interactive Matplotlib
backend, set `archive` to the path printed at publication and run:

```bash
mamba run -n monodepth-data-aggregator python -m ds_utils.preview "$archive"
```

Click the RGB image or range map to mark the same pixel in both views.
For valid geometry, the viewer displays its Euclidean range and camera-space
XYZ coordinates and circles its point in the cloud. Missing geometry is
shown as missing range. Press Escape to clear the probe. Use the toolbar's
zoom tool to inspect individual source pixels when the image is displayed
smaller than its native resolution.

### Convert a short Hypersim frame list

Pass the frame numbers for one scene and camera in the order you want them
processed. Start with a read-only check.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_001 cam_00 0 1 2 --check-only
```

To publish the list, use the same mount confirmation as for a single frame.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_001 cam_00 0 1 2 \
    --expected-mount "$target" --expected-source "$source" --expected-mount-root "$fsroot"
```

The command stops at the first failed frame and reports its scene, camera and
frame number. Earlier published frames remain available. After resolving the
failure, rerun the same list. The converter revalidates the inputs and reuses
identical archives. If an archive differs, publication reports a conflict and
preserves it. Use `--preview` with one frame or open its saved archive through
the sample browser.

## Validate a sample

This synthetic pair of pixels uses a backward-facing ray and a ray with zero Z.
Rays are required across the grid, including at the pixel with missing range.

```bash
mamba run -n monodepth-data-aggregator python - <<'PY'
import numpy as np

from ds_utils.sample import validate_sample_arrays

arrays = {
    "rgb": np.array([[[1, 0, 0], [0, 0, 1]]], dtype=np.float32),
    "range_m": np.array([[5, np.nan]], dtype=np.float32),
    "rays": np.array([[[0.6, 0, -0.8], [0, 1, 0]]], dtype=np.float32),
    "geometry_valid": np.array([[True, False]]),
}
validate_sample_arrays(**arrays)
print("Sample arrays are valid")
PY
```

Replacing `np.nan` with `0` raises a `ValueError` for `range_m`. See the
[array validation contract](docs/sample-contract-v1.md#array-validation)
for supported fields and the scope of the checks.

## Write and inspect a synthetic sample on Linux

Run this from the checkout with the project environment ready. It uses
`findmnt` to identify the mount of a new temporary directory and writes a
central-camera fixture with per-pixel rays. Intrinsics are optional. The
temporary directory is cleaned up on exit.

```bash
mamba run -n monodepth-data-aggregator python - <<'PY'
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np

from ds_utils.writer import write_sample

with TemporaryDirectory() as work:
    root = Path(work).resolve()
    raw, std = root / "raw", root / "std"
    raw.mkdir()
    std.mkdir()
    (raw / "fixture.txt").write_text("synthetic source\n", encoding="utf-8")
    report = subprocess.check_output([
        "findmnt", "--first-only", "--target", str(std), "--nofsroot",
        "--json", "--output", "TARGET,SOURCE,FSROOT",
    ])
    volume = json.loads(report)["filesystems"][0]
    options = dict(
        destination=std, raw_roots=[raw],
        expected_mount=volume["target"], expected_source=volume["source"],
        expected_mount_root=volume["fsroot"],
        metadata={
            "dataset": "synthetic", "release": "example-1", "source_id": "fixture",
            "source_path": "fixture.txt", "hierarchy": ["example"],
            "adapter_version": "1", "preprocessing": {},
        },
        rgb=np.array([[[1, 0, 0], [0, 1, 0], [0, 0, 1]]], dtype=np.float32),
        range_m=np.array([[5, 2, np.nan]], dtype=np.float32),
        rays=np.array([[[0.6, 0, -0.8], [0, 1, 0], [0, 0, 1]]], dtype=np.float32),
        geometry_valid=np.array([[True, True, False]]),
    )
    path = write_sample(**options)
    reused = write_sample(**options) == path and list(std.iterdir()) == [path]
    print("Retry reused the archive:", reused)
    with ZipFile(path) as archive:
        print("Source:", json.loads(archive.read("metadata.json"))["source_path"])
        with archive.open("range_m.npy") as ranges, archive.open("rays.npy") as rays:
            points = np.load(ranges, allow_pickle=False)[..., None] * np.load(rays, allow_pickle=False)
            print("Camera-space points (m):", points)
PY
```

Expect `True`, `fixture.txt` and three reconstructed points, `[3, 0, -4]`,
`[0, 2, 0]` and `[nan, nan, nan]`. The temporary volume must support Linux
anonymous files (`O_TMPFILE`), hard links and directory sync. See the
[archive format and retry behavior](docs/sample-contract-v1.md#draft-archive).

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
using it. The draft writer holds the verified directory open and checks mounts
at the exact archive path. Other nested mounts can coexist with a flat archive
write. Run the legacy scripts only as reference material.

## Browse published samples

From the checkout, list published Hypersim samples by release, scene and
camera. Omit the scene and camera arguments to list the full dataset.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim ai_001_001 cam_00
```

Copy the indented source ID to open the frame in the linked RGB, metric
range and point-cloud preview. This requires an interactive display.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim ai_001_001 cam_00 \
    --open 'evermotion_dataset/scenes/ai_001_001/images/scene_cam_00_final_hdf5/frame.0000.color.hdf5'
```

The command reads metadata from ZIP files directly under the configured
`std` directory. It reports unreadable metadata on stderr and continues
listing usable records. Sample arrays are read when a frame is opened.
Pass `--release` if a source ID appears in multiple releases. Each invocation
scans the directory, and listing holds the matching metadata records in
memory for sorting.

## Save choices in a curation project

Run these commands from the checkout on Linux. Use an existing project
directory outside the configured dataset directories. A new project starts
with every sample excluded unless its default policy is changed in the
curation window. Exact sample and hierarchy rules override that fallback.

```bash
project_dir=$(mktemp -d)
project="$project_dir/keep.json"
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim --project "$project" --select
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim ai_001_001 --project "$project" --exclude
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim --project "$project"
```

The sample in `ai_001_001` displays `[ ]`. Change `--exclude` to
`--clear` to remove the scene rule and inherit the dataset selection.
The same positional hierarchy arguments work for camera or deeper groups.
For a sample edit, omit the positional hierarchy and pass both
`--release 'Hypersim public image release (ICCV 2021)'` and
`--sample SOURCE_ID`, using the source ID printed beneath the release and
hierarchy headings. Use a different project file for an independent selection.

An exact sample rule takes precedence. Otherwise the longest matching
hierarchy prefix wins, with release-specific rules winning ties. A dataset
rule supplies the next fallback, followed by the project default inclusion
policy. Group rules also apply to matching archives published later. Project
edits save rules without scanning the catalog. Listing evaluates those rules
against the current catalog. Project edits never write standardized archives.

### Curate with the desktop viewer

From the checkout on a desktop with Tk, Matplotlib and OpenGL available, open
the same project in the graphical browser.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim --gui --project "$project"
```

Expand the release, scene and camera rows to find published frames. Use
the arrow keys to move through the tree or click a row. Group rows show
included and total sample counts. Each row has one Include checkbox; clicking
it flips that row's effective inclusion and saves a rule. Right-click its
checkbox to clear the rule and inherit from its parent or the project default.
Use **Include uncurated samples by default** above the hierarchy to choose
whether samples without a matching rule are included or excluded. Edits save
immediately to the project file and are available to terminal listing and
manifest export.

Select a dataset, release, scene or camera to browse its frames. The gallery shows up to three frames per page. Use **Previous** and **Next** to move through the group. Each row shows RGB, Z-depth, an RGB/Z-depth overlay for checking pixel alignment,
the unit-ray Z component and a valid Z-depth histogram. All image views
retain their native pixel grid without resampling. Select an individual sample
to show its 2D views. Click **Open 3D view** to launch the full-resolution
point cloud in Polyscope. It includes every pixel with valid geometry, opens
facing forward along the camera axis, and uses +X right and +Y down. Drag to
rotate and inspect the point cloud.

The viewer opens one dataset and one project at a time. It scans metadata
at startup and builds a tree of all published entries. Reopen it to pick
up newly published frames or project edits made in another session.

On Linux, if the desktop text remains tiny, install the Xft build of Tk in
the project environment and reopen the viewer. This build supports scalable
fonts on X11.

```bash
micromamba install -n monodepth-data-aggregator -c conda-forge 'tk=8.6.13=xft*'
```

## Export and verify a selected sample manifest

With `project` and `project_dir` set as in the curation example, clear the
scene exclusion and export the result from the checkout.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim ai_001_001 --project "$project" --clear
manifest="$project_dir/selection-manifest.json"
micromamba run -n monodepth-data-aggregator python -m ds_utils.manifest hypersim --project "$project" > "$manifest"
micromamba run -n monodepth-data-aggregator python -m ds_utils.manifest --verify "$manifest"
```

Pass multiple dataset names to export across datasets. The manifest fixes the
selected set by dataset, release and source ID, with a SHA-256 checksum of
each archive. Verification uses the current local storage configuration and
works independently of the project file. It fails if a listed archive is
unavailable or its bytes change. Regenerating against the same selection and
catalog produces identical JSON.

Export reads metadata for the entire supplied catalog and stops on catalog
errors. It reads selected archives in full for hashing. Verification reads
only the listed archives. The checksum covers stored bytes. Array validation
and geometric checks are part of standardization.


Version 2 manifests also store the dataset list, selection rules and fallback
policy used for export. To repeat that selection against the current catalogs,
run the following command. Replay fails if a newly published frame would now
be selected. Ordinary verification keeps checking the frozen set. Version 1
manifests support ordinary verification.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.manifest --replay "$manifest"
```

### Read the selected samples in Python

From the checkout, pass a loaded manifest and the locally configured standardized
roots to the iterator. It yields a metadata dictionary and NumPy arrays for each
entry, including any stored observation and fill masks. Each archive is hashed
and its spatial arrays validated before the sample reaches the caller. A failure
later in the manifest raises at that entry. Exhaust the iterator to check every
sample. The iterator preserves source resolution and manifest ordering.

```python
import json
from pathlib import Path

from config import dataset_paths
from ds_utils.manifest import iter_samples

manifest = json.loads(Path("selection-manifest.json").read_text(encoding="utf-8"))
roots = {name: paths["std"] for name, paths in dataset_paths.items()}
for metadata, arrays in iter_samples(manifest, roots):
    valid = arrays["geometry_valid"]
    points_m = arrays["rays"][valid] * arrays["range_m"][valid, None]
    print(metadata["dataset"], metadata["source_id"], len(points_m))
```

### Apply project-specific processing

Freeze a processing recipe from the exported manifest. This example takes a
512 × 384 crop starting at source column 128 and row 64, then keeps samples
with valid geometry in at least 95% of the cropped pixels.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.aggregate freeze "$manifest" \
    --crop 128 64 512 384 --min-valid-fraction 0.95 > "$project_dir/cropped-recipe.json"
micromamba run -n monodepth-data-aggregator python -m ds_utils.aggregate audit "$project_dir/cropped-recipe.json"
```

The version 1 recipe embeds the frozen manifest, crop rectangle and threshold.
Keep it with the project. The audit emits one JSON record per candidate with
its identity, measured coverage and inclusion decision. An out-of-bounds crop
raises an error. Omitting the crop preserves the full image. The default
coverage threshold is zero, including samples with no valid geometry.

In the Python example above, load the recipe JSON and use
`ds_utils.aggregate.iter_project_samples(recipe, roots)` in place of
`iter_samples(manifest, roots)`. All spatial arrays share the same crop,
including optional provenance masks and calibrated rays. Output pixel (0, 0)
corresponds to the crop's source origin. When present, the returned pinhole
principal point is expressed on the cropped grid. The source archive and its
dataset preprocessing record remain available through the embedded manifest.

The [iBims-1 core raw adapter](docs/datasets/ibims-1.md) supports single-image conversion and has been checked against released floor and wall planes. Pass both `hypersim` and `iBims-1` to the manifest exporter to build a mixed selection.
