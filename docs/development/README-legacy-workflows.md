# MonoDepthDataAggregator

This project provides a workflow for standardizing, inspecting, curating and
aggregating monocular depth datasets. The installable library validates and
writes central-camera samples described by the [current sample
contract](docs/sample-contract-v2.md). The common user workflow has three
commands.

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

## The three project commands

After configuring absolute `raw`, `std` and `std_viz` paths in the local
`config_local.py`, run these from the checkout with the project environment
active:

```bash
python -m standardize
python -m wipe
python -m curate
```

`standardize` discovers the configured supported releases, skips samples
already present in the sample catalog, and resumes at unfinished sources.
Each sample is published atomically, so rerunning after interruption reuses
completed samples. It currently supports the full configured Hypersim,
WMGStereo, NYU Depth V2 labeled and iBims-1 core releases. It reports an
incomplete exit status for missing raw paths or configured datasets without a
validated adapter. HAMMER still lacks independently established metric depth
semantics/calibration, DIODE lacks a publication-ready geometry calibration,
and the configured RDR2 raw path is currently absent; the command will not
invent conversions for those datasets. Hypersim frames that need the authors'
camera parameter CSV require that CSV beside the raw release or under its
`contrib/mikeroberts3000` directory.

`wipe` removes everything inside each configured standardized `std` folder,
including the sample catalog. It preserves raw datasets and visualization
folders. It verifies the configured output volumes and raw/output separation
before deleting. Run it only when you intend to discard all standardized
samples. Then run `python -m standardize` to rebuild from the beginning.

`curate` opens the desktop curation and visualization GUI for all configured
standardized datasets. It stores selection rules in the local
`projects/curation.json` file. The desktop needs Tk, Matplotlib and OpenGL,
provided by `environment.yml`.

The commands work in an activated environment or through, for example,
`mamba run -n monodepth-data-aggregator python -m standardize` (replace
`standardize` with `wipe` or `curate` for the other commands).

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
[array validation rules](docs/sample-contract-v2.md#canonical-arrays)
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
    reused = write_sample(**options) == path and path.suffix == ".npz"
    print("Retry reused the NPZ sample:", reused)
    with np.load(path, allow_pickle=False) as sample:
        metadata = json.loads(sample["metadata"].item())
        print("Source:", metadata["source_path"])
        points = sample["range_m"][..., None] * sample["rays"]
        print("Camera-space points (m):", points)
PY
```

Expect `True`, `fixture.txt` and three reconstructed points, `[3, 0, -4]`,
`[0, 2, 0]` and `[nan, nan, nan]`. The temporary volume must support Linux
anonymous files (`O_TMPFILE`), hard links and directory sync. See the
[NPZ format and four-level sharding](docs/sample-contract-v2.md#four-level-catalog-sharding).

## Migrate existing standardized samples

Existing flat v1 ZIP samples can be migrated without rereading raw data. The
migrator verifies each legacy ZIP, writes a v2 `.npz` file into the four-level
tree, reopens it and compares every array and metadata field. It keeps the old
ZIPs unless `--delete-legacy` is supplied. After confirming the configured
`std` mount values, run:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.migrate_samples \
    --expected-mount "$target" --expected-source "$source" \
    --expected-mount-root "$fsroot" --delete-legacy
```

The legacy files are removed only after all matching NPZ samples verify in the
browser catalog. If the process is interrupted, rerunning the command safely
reuses byte-identical NPZ samples and continues the migration.

## Convert NYU Depth V2 labeled frames

Install the optional HDF5 reader if the project environment does not already
include it:

```bash
micromamba run -n monodepth-data-aggregator python -m pip install --no-build-isolation --no-deps '.[nyu]'
```

The adapter reads only the manually acquired `nyu_depth_v2_labeled.mat` under
the configured `NYU-Depth-V2.raw` directory. Begin with a read-only check of the
entire 1,449-frame labeled release:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.nyu --all --check-only
```

For publication, confirm the configured `std` destination is on the intended
writable volume and has enough free space. Then pass the independently
confirmed mount values:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.nyu --all --expected-mount "$target" --expected-source "$source" --expected-mount-root "$fsroot"
```

The converter preserves the full source grid and file hierarchy, uses the
unfilled `rawDepths` field, corrects depth-camera axial measurements for the
RGB-camera baseline, and marks the source observation mask. It excludes zero,
non-finite and source-clamped 10 m values. A failed batch can be rerun: the
writer reuses identical archives and reports content conflicts without
replacing them. See the [release-specific geometry evidence and limitations](docs/datasets/nyu-depth-v2.md).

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
using it. The writer holds verified directory handles open, creates the four
shard levels without following symlinks, and rejects nested mounts under the
standardized dataset root. Run the legacy scripts only as reference material.

## Curate and visualize all standardized datasets

From the repository checkout, launch the desktop curation and visualization
application with one command:

```bash
micromamba run -n monodepth-data-aggregator python -m curate
```

With the `monodepth-data-aggregator` environment already activated, the same
command is `python -m curate`. It reads the local `config_local.py` and opens
the dataset hierarchy without enumerating every archive or creating a row for
every sample. Releases and hierarchy branches load as you expand them, and
samples load in bounded pages. Missing `std` folders are skipped. Existing
archives without an indexed hierarchy are cataloged in the background; the
window remains usable while that resumable work runs. New samples add their
metadata during standardization. The curation index is kept with ignored local
project state, separate from standardized data. The selection project is
`projects/curation.json`. The desktop needs Tk, Matplotlib and OpenGL; these
are included in `environment.yml`.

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

The tree provides paged access to every published sample across datasets.
Project rules remain scoped to their dataset. Reopen `curate` to pick up newly
published frames or project edits made in another session.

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

The [iBims-1 core raw adapter](docs/datasets/ibims-1.md) supports single-image conversion and has been checked against released floor and wall planes. The [NYU Depth V2 labeled adapter](docs/datasets/nyu-depth-v2.md) supports the full labeled release with RGB-camera-centered geometry. Pass `hypersim`, `iBims-1` and `NYU-Depth-V2` to the manifest exporter to build a mixed selection.
