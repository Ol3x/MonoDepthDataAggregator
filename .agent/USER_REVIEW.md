# Human Evaluation and Feedback

## NYU Depth V2 labeled integration — 2026-12-01

Added a resumable adapter and published all 1,449 labeled frames to the
configured NYU standardized-data directory. The adapter uses unfilled
`rawDepths`, accounts for the RGB/depth camera baseline, excludes values at
the source's 10 m clamp, and preserves both the raw filename hierarchy and
the separate HDF5 scene label. A full-release geometric correspondence audit
and exact archive-to-source readback are recorded in [the dataset note](../docs/datasets/nyu-depth-v2.md).

Optional local review:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse NYU-Depth-V2
```

The named scene in `scenes` differs from the original RGB filename's parent
for 250 frames. No scene/split mapping is inferred. Absolute sensor accuracy,
license terms and the official split mapping remain unresolved.

Feedback:

## DIODE field of view — 2026-12-01

The earlier question about the intrinsics note now has a public reference. The local file matches the authors’ devkit byte for byte. Its acquisition history and applicability to the extracted crops remain unknown. The diagnostic accepts horizontal and vertical angles directly. On two new validation scans, the narrower angles from devkit issue #20 gave median errors near half a pixel. Metric conversion remains gated.

Optional replay from the checkout with the configured DIODE extraction, already verified:

```bash
export XDG_CACHE_HOME=/tmp/mdda-session-cache OPENBLAS_NUM_THREADS=1
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors"
val="$raw/val/val/indoors/scene_00020/scan_00184/00020_00184_indoors"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py \
  "${train}_100_000.png" "${train}_120_000.png" fit-3d --fov-deg 42.3 32.4 \
  --test-pair "${val}_050_000.png" "${val}_070_000.png"
```

Expect 22/22 transfer matches within two pixels and a median error of 0.52 px. The [full comparison](../docs/datasets/diode.md#checking-the-published-fields-of-view) includes the broader angles, outdoor scan, provenance and limitations. The existing RDR2 device question and configuration instructions still apply.

Feedback:

## DIODE matched depth — 2026-12-01

The read-only overlap tool now compares range and axial depth using source-valid RGB correspondences. All three sampled scans favored axial depth. Absolute units and release calibration remain unresolved. The earlier request for the origin of the intrinsics note remains open. [Measurement details](../docs/datasets/diode.md#testing-axial-depth-against-range-at-matched-corners)

Optional replay from the checkout with the configured local extraction, already exercised:

```bash
export XDG_CACHE_HOME=/tmp/mdda-session-cache OPENBLAS_NUM_THREADS=1
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors"
val="$raw/val/val/outdoor/scene_00022/scan_00193/00022_00193_outdoor"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py \
  "${train}_100_000.png" "${train}_120_000.png" fit-3d --fx 1332 --fy 1332 \
  --test-pair "${val}_000_000.png" "${val}_020_000.png" --compare-depth
```

Expect 102 registered, depth-valid matches and 62 with enough predicted axial change to compare. The median fractional discrepancies are 0.05280 for range and 0.00105 for axial depth. RDR2's configured raw directory remains absent, and the earlier device and acquisition instructions still apply.

Feedback:

## DIODE coupled rotation — 2026-11-30

The RGB overlap diagnostic can fit a three-axis rotation on one scan and apply it unchanged to another. At fixed fx=fy=1332, three transfer scans had median pixel errors between 0.43 and 0.53. The [dataset notes](../docs/datasets/diode.md#transferring-a-coupled-rotation-across-scans) give the sample IDs and limits. Depth quantity and metric scale remain open.

Optional replay from the checkout with the configured extraction (already verified):

```bash
export XDG_CACHE_HOME=/tmp/mdda-session-cache
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors"
val="$raw/val/val/outdoor/scene_00022/scan_00193/00022_00193_outdoor"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "${train}_100_000.png" "${train}_120_000.png" fit-3d --fx 1332 --fy 1332 --test-pair "${val}_000_000.png" "${val}_020_000.png"
```

Expect a source-to-target rotation matrix, 27/31 training matches and 107/109 transfer matches within two pixels. The earlier request for the local intrinsics note's origin remains open.

Feedback:

## DIODE rotation fit — 2026-11-30

The overlap tool can estimate the active focal length and pitch or yaw directly from two RGB crops. On a separate outdoor scan the indoor pitch estimate predicted 87/89 matched corners within two pixels. The indoor yaw estimate predicted 2/109. Calibration, depth interpretation and metric scale remain open.

Optional reproduction from the repository root with the configured DIODE extraction:

```bash
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors_100"
val="$raw/val/val/outdoor/scene_00022/scan_00193/00022_00193_outdoor_000"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "${train}_000.png" "${train}_020.png" pitch --fit-rotation
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "${val}_000.png" "${val}_020.png" pitch 19.842612 --fy 1332 --rgb-matches
```

Expect 1332 px and 19.842612° on the indoor pair, then a 0.37 px median error on the outdoor pair. Both commands were exercised locally. The earlier request for the origin of the local intrinsics note remains open.

Feedback:

## DIODE independent RGB correspondences — 2026-11-30

The overlap diagnostic now scores a camera hypothesis against corners matched directly between two RGB crops. Both tested hypotheses missed the matched corners on the six pairs listed in the [DIODE measurements](../docs/datasets/diode.md#independent-rgb-correspondence-check). DIODE calibration and the origin of the local intrinsics note remain open.

Optional reproduction from the repository root with the configured DIODE train extraction:

```bash
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
scan="$raw/train/train/indoors/scene_00000/scan_00000"
a="$scan/00000_00000_indoors_100_000.png"
b="$scan/00000_00000_indoors_100_020.png"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "$a" "$b" pitch 20 --rgb-matches
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "$a" "$b" pitch 20 --rgb-matches --fx 1241.534 --fy 1297.884
```

Expect 17 matches in both runs, with median errors of 137.88 and 8.28 pixels. Both report 0/17 within two pixels. These commands were verified locally.

Feedback:

## Source distribution verification — 2026-11-30

Run `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -p test_packaging.py -v`. Expect an offline build, temporary wheel installation and passing import checks.

Feedback:

## iBims-1 plane audit — 2026-11-30

Run `micromamba run -n monodepth-data-aggregator python -m ds_utils.ibims_planes corridor_03`. Inspect wall label 5, which should report 49,272 valid pixels and a median residual near 5.004 mm. See the [core-wide audit](../docs/datasets/ibims-1.md#core-wide-plane-audit) for the full check.

Feedback:

## iBims-1 and real mixed aggregation — 2026-11-30

Run `micromamba run -n monodepth-data-aggregator python -m ds_utils.ibims corridor_01 --check-only`. Expect 306,965 valid pixels. The frame is published locally. To inspect it, run `micromamba run -n monodepth-data-aggregator python -m ds_utils.browse iBims-1 --gui --project projects/ibims-review.json`. See [dataset notes and acquisition](../docs/datasets/ibims-1.md).

Feedback:

## Project processing recipes — 2026-11-30

Run the [project processing example](../README.md#apply-project-specific-processing). For the three published Hypersim frames the example crop gives three inclusion records with valid_fraction 1.0.

Feedback:

## Reading frozen mixtures — 2026-11-30

Export a manifest and run the [Python consumption example](../README.md#read-the-selected-samples-in-python) from the checkout, setting the manifest filename to your export. Each selected frame should print its dataset, source ID and number of valid points.

Feedback:

## Reproducible selection replay — 2026-11-30

Follow the [manifest example](../README.md#export-and-verify-a-selected-sample-manifest) to export and replay a project. Both commands should succeed on the same catalog. Replay after another matching archive is published should report changed selection.

Feedback:

## DIODE investigation — 2026-11-30

The [DIODE inspection guide](../docs/datasets/diode.md) includes manual acquisition and exact commands for repeating the overlap check. If you know which release supplied the local intrinsics note, please record its origin here.

Release or calibration provenance:

## Paged curation gallery — 2026-11-30

Run `micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim --gui --project projects/hypersim-review.json`. Selecting the dataset root should show the three published frames. Selecting a frame should switch to its individual inspection view. Groups with four or more frames show Previous and Next. The local catalog currently fits on one page.

Feedback on the gallery or a defect:

## Larger hierarchy rows and default inclusion policy — 2026-11-30

Launch curation with your existing project or a new project:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim --gui --project projects/hypersim-review.json
```

Hierarchy rows and Include checkboxes should now be noticeably larger. Each
row has one Include checkbox; clicking it flips that row's effective state.
Right-click its checkbox to clear the row rule. Use **Include uncurated
samples by default** to switch the project fallback between include and
exclude. Existing version 1 projects continue to default to exclude. Please
record whether the rows and checkboxes are large enough for comfortable use,
and whether checkbox state and clearing rules are easy to understand.

## Review separate sample views — 2026-11-30

Select a scene, then select one of its samples. The right pane should show one row with RGB, depth, ray Z and histogram. Use Open 3D view to launch Polyscope. Clicking a gallery image should select the sample without opening Polyscope.

## Check scene navigation responsiveness — 2026-11-30

Select the Hypersim scene or camera row. The window should respond immediately while RGB and range thumbnails appear progressively. Select a frame to open Polyscope without waiting for a second array read in the curation window.

## Polyscope desktop renderer — 2026-11-30

The sample 3D view now opens in Polyscope. Confirm the Tk curation window
remains responsive while the Polyscope window is open. The point cloud
should contain every pixel with valid geometry, colored from RGB, facing +Z,
with +Y down and +X right.

## Scene previews and Polyscope sample view — 2026-11-30

To try the new flow, open the curation window and select the ai_001_001
scene row. It should show paired RGB and range previews for its three
published frames. Click a preview or frame row to open a browser tab with
the full point cloud. The desktop needs OpenGL 3.3 support.

## Full-resolution point clouds — 2026-11-30

Reopen the viewer with your existing project and select frame 0001. Expect
the point-cloud title to show 786,432 points. Rotate it or click a pixel to
probe the geometry. Redrawing the full cloud can take longer.

## Camera-facing point cloud — 2026-11-30

Reopen the viewer with your existing project and choose a frame. The point
cloud should open upright, facing in the same direction as the RGB image.
Drag to see the depth from another angle. The Z ticks can overlap in the
head-on view.

## Increase desktop text size — 2026-11-30

The scalable Tk build is installed in the project environment. Close and
reopen the viewer using the same launch command and project file. The
tree, buttons and status text should now be larger. See the walkthrough
below if you need the launch command.

## Curate the three published Hypersim frames — 2026-11-30

From the checkout on a desktop with the project environment installed:

```bash
project_dir=$(mktemp -d)
project="$project_dir/keep.json"
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim --gui --project "$project"
```

Select the dataset and click **Include**. Expand the release and select
`ai_001_001`, then click **Exclude**. Expand the scene and `cam_00`,
choose frame `0001`, and click **Include**. Expect the dataset row to show
`1/3`, with a linked preview for frame `0001`. Close the viewer and repeat
the launch command to confirm the same choice persists. The viewer loads the
published catalog when it opens and can truncate long hierarchy labels.

Is it easy to tell which rule includes or excludes a particular frame?
Record observations or defects in the existing feedback section below.

## Browse the expanded Hypersim sample set — 2026-11-30

Frames 1 and 2 of `ai_001_001/cam_00` are now saved with frame 0 in the
configured `std` directory. The writer checks the exact archive entry after
sync and reports a changed entry rather than returning its path.

From the checkout, open the catalog and then preview frame 1 on a desktop.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim ai_001_001 cam_00
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse hypersim ai_001_001 cam_00 \
    --open evermotion_dataset/scenes/ai_001_001/images/scene_cam_00_final_hdf5/frame.0001.color.hdf5
```

Expect frames `0000`, `0001` and `0002` under the same camera. Click the
RGB or range panel to mark the same pixel in both images and in the cloud.
Press Escape to clear the marker, or drag to rotate the cloud. The desktop
preview requires an interactive Matplotlib backend. This checkpoint verified
publication and retry for two frames in one camera. Record any feedback in
the existing section below.

## Check or convert a short Hypersim frame list — 2026-11-30

From the checkout, run this optional read-only check in the existing project
environment.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_001 cam_00 2 0 1 --check-only
```

Expect three lines in the requested order `0002`, `0000`, `0001`, each
reporting a 1024 × 768 frame with 786,432 valid pixels. Publication uses
the same frame list and confirmed mount values as in the README. An error
reports the frame and stops the list. A retry preserves identical archives.
This session verified real conversion and renders in memory. Nested sandbox
mounts blocked publication at the configured Hypersim `std` directory, and
the display was inaccessible. The existing frame 0 archive is still
available. [Hypersim frame list commands](../README.md#convert-a-short-hypersim-frame-list)

For future curation, do you usually have frame IDs in hand, or would you
start by stepping through a camera sequence? The existing feedback section
accepts answers and defect reports.

## Export a selection manifest — 2026-11-30

Follow [Export and verify a selected sample manifest](../README.md#export-and-verify-a-selected-sample-manifest)
after the curation example. The JSON should list the published Hypersim frame
and verification should report one archive. An excluded frame produces an
empty list. The manifest command hashes whole selected archives. On larger
projects this requires a full read of each selected ZIP. Feedback can go in
the existing section below.

## Save a curation project — 2026-11-30

Run the three commands in [Save choices in a curation project](../README.md#save-choices-in-a-curation-project).
Expect `[ ]` beside the sample after excluding its scene. Repeat the scene
command with `--clear`, then list again. Expect `[x]`. A different project
filename starts with `[ ]`. Selection is available through the terminal on
Linux. Export and graphical selection are pending. Record any friction with
the commands or selection precedence in the feedback section below.

## Browse published samples — 2026-11-30

Run the two commands in [Browse published samples](../README.md#browse-published-samples)
from the checkout. The first should show the release, scene and camera above
the frame's source ID. The second should open RGB, range and a rotatable
point cloud for that frame. If the first command returns no matches, check
the configured Hypersim std directory for the published archive. The
browser scans metadata on each invocation. Record feedback in the existing
section below. Previous acquisition questions remain open.

This file is maintained jointly by the development agent and the user.

## Latest development session

### Inspect the published Hypersim frame — 2026-11-30

The first frame of `ai_001_001/cam_00` is saved under the configured Hypersim
`std` directory. From the checkout, reopen it with the following commands.

```bash
std=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["hypersim"]["std"])')
archive="$std/b7d4e0958fc9a89dadfaed6591c4898139ea01d785af16e65b0f978a83d69d7b.zip"
micromamba run -n monodepth-data-aggregator python -m ds_utils.preview "$archive"
```

Expect aligned RGB and range views for a 1024 × 768 frame. Click either
image to display the same source pixel in both and highlight its 3D point.
Press Escape to clear the probe. Drag the cloud to rotate it. An interactive
Matplotlib backend is required. Use the toolbar zoom to target individual
pixels at reduced display sizes. The RDR2 mount and acquisition questions
remain open. Record preview feedback in the existing feedback section.

### Reopen a standardized archive — 2026-11-30

Set `archive` to an existing standardized ZIP path and run from the checkout:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.preview "$archive"
```

With an interactive desktop backend, expect aligned RGB and range views and
a rotatable point cloud. Corrupt ZIP files produce an error with the path.
The configured Hypersim output volume remains read-only. The real-frame
round trip was checked in memory and rendered with Agg. Record any viewer
defects in the feedback section below.

### Hypersim frames with missing geometry — 2026-11-30

The persistent `monodepth-data-aggregator` environment is installed. Save
the [authors' camera parameter CSV](https://github.com/apple-aiml-research/ml-hypersim/blob/main/contrib/mikeroberts3000/metadata_camera_parameters.csv)
locally and set `camera_csv` to its path. From the checkout run:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_003 cam_00 0 \
    --camera-parameters "$camera_csv" --check-only --preview
```

Expect 751,087 valid pixels out of 786,432. Unrendered pixels have calibrated
directions and appear as missing range. In the sandbox, set
`XDG_CACHE_HOME=/tmp/monodepth-process-cache` for Micromamba's run lock.
Actual publication still requires a session with write access to the
configured Hypersim std mount. The RDR2 acquisition and mount questions
below remain open. Feedback can be recorded in the existing feedback section.

### Hypersim single-frame workflow — 2026-11-30

From the checkout, with the project environment and dependencies installed:

```bash
mamba run -n monodepth-data-aggregator python -m ds_utils.hypersim ai_001_001 cam_00 0 --check-only --preview
```

Expect a 1024 × 768 frame with 786,432 valid pixels and three views.
Drag the point cloud to rotate it. The metric range map and RGB share image
axes. Interactive preview needs a desktop Matplotlib backend. Use the
[publication command in the README](../README.md#convert-and-inspect-one-hypersim-frame)
from a session where the intended Hypersim `std` mount is writable. Both
`std` and `std_viz` were present but read-only in this session. No dataset
paths were changed. The viewer renders in memory. Missing directions at
unrendered pixels are reported explicitly. Validation covered one frame.

Feedback for this workflow may be recorded below under **User feedback**.

## Urgent development priority

Development has become excessively focused on infrastructure and synthetic tests without producing usable standardized samples.

The immediate objective is to:

1. Select one locally available dataset.
2. Successfully convert at least one real sample into the general central camera representation.
3. Save it in the configured standardized output directory.
4. Visualize its RGB image, depth map and reconstructed point cloud.
5. Verify the geometric correctness of the result.
6. Provide a simple command allowing the user to reproduce and inspect the result.

Prioritize this end-to-end milestone over additional infrastructure development. Address missing functionality and dependencies as they become necessary for achieving this objective.

### High-priority architectural correction — user feedback

The current development is excessively centered on pinhole camera intrinsics, including in geometry utilities, tests and documentation. This contradicts the intended geometric generality of the project.

The framework must adopt a general central camera representation based on arbitrary per-pixel unit ray directions originating from a common camera center.

Prioritize the following:

- Audit all existing code, tests, documentation and sample specifications for unnecessary pinhole assumptions.
- Refactor general-purpose geometric operations around ray maps.
- Clearly separate general central camera geometry from pinhole-specific utilities.
- Develop comprehensive tests using non-pinhole central camera ray maps.
- Investigate Hypersim's camera model using primary sources and available local dataset files.
- Correct the development roadmap to reflect this architectural requirement.

Do not proceed with additional dataset integrations until the core representation is demonstrably projection-model-independent within the class of central cameras.

Existing pinhole utilities may be retained where scientifically correct and useful, but they must not dictate the framework's architecture.

This correction takes priority over the existing development backlog.

## Native-grid and central-camera checkpoint

The unused pinhole resize method was removed. A synthetic archive preserves per-pixel rays with signed Z and works without pinhole intrinsics. With the project environment installed, run `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` and expect 51 passes. This checks synthetic samples only. Six configured raw roots were readable, and RDR2 was absent at its configured path. Existing acquisition instructions and open questions below still apply.

## Previous development session

2026-11-30 — The Linux output preflight now checks that `std` or `std_viz`
would land on the intended device, outside every configured raw tree, with
write permission and enough available space. It leaves absent destinations
absent. All 42 tests passed, and the installed API was exercised on live
writable and read-only mounts.

Optional reproduction from the repository root with the project environment
already created.

```bash
mamba run -n monodepth-data-aggregator python -m unittest discover -s tests -p test_storage.py -v
```

Expect 12 passing tests on Linux. To inspect an actual destination, use the exact
`findmnt` and Python commands in [Check an output volume on Linux](../README.md#check-an-output-volume-on-linux).
First identify the intended volume, then fill in its confirmed mount values and
run the example from the checkout. Repeat with `std_viz` and its intended volume
if that role is on a different filesystem. The example prints the verified
destination or explains the first failed check.

The preflight covers the current Linux mount namespace and space at the time
of the check. Writer integration, quota and write-time failures remain pending.
Environment creation used cached packages and a temporary Micromamba root
because the default home registration is blocked in the sandbox. No new feedback
questions this session. The existing NYU crop and RDR2 questions remain open.

## Previous development session — spatial array validation

2026-11-30 — The library now checks the v1 spatial arrays for common shape,
dtype, valid RGB, positive finite metric range at valid pixels, and finite
forward unit rays. It also checks that an observed pixel cannot be marked
filled when both provenance masks are supplied. The installed example and all
30 tests passed in local Micromamba environments.

Optional manual check from the repository root. Create the environment first
only if it is missing. The install command also brings NumPy into an existing
project environment.

```bash
mamba env create --file environment.yml
mamba run -n monodepth-data-aggregator python -m pip install --no-build-isolation .
mamba run -n monodepth-data-aggregator python -m unittest discover -s tests -p test_sample.py -v
```

Expect nine passing tests. Run the shell block in
[Validate a sample](../README.md#validate-a-sample) to see
`Sample arrays are valid`. Replacing `np.nan` with `0` in that block should
raise a `ValueError` for `range_m`. With Micromamba, use `micromamba create`
and `micromamba run`.

The checks cover in-memory numeric arrays. Metric scale, camera calibration,
alignment and provenance metadata require separate verification. The sandbox
blocked home environment registration. Testing used temporary Micromamba
roots and cached packages and wheels. No new feedback questions this session.

## Previous development session — scalar packaging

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
- **Other configured datasets.** After the user's std wipe, only the 100-sample iBims-1 catalog has been republished. Hypersim, WMGStereo and NYU std roots are absent. Run `python -m standardize` to resume supported adapters. HAMMER and DIODE lack validated adapters; RDR2 raw is absent. See `.agent/PROGRESS.md` for current status.

## Resolved feedback

None recorded yet.
