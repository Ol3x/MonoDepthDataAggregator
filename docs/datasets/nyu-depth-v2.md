# NYU Depth V2

## Release and acquisition

The current investigation covers the **labeled** NYU Depth V2 release described by Silberman et al. at ECCV 2012. The authors provide a labeled MATLAB file, separate raw captures and a toolbox. If the labeled file is missing, manually obtain the Labeled dataset from the authors and place `nyu_depth_v2_labeled.mat` in the configured `NYU-Depth-V2.raw` directory. The applicable reuse terms have yet to be verified by this project. [NYU Depth V2 release page](https://cs.nyu.edu/~fergus/datasets/nyu_depth_v2.html) (accessed 2026-11-30).

## Author-documented fields

The labeled release contains 1,449 aligned RGB and depth frames. `depths` contains filled depth in meters. `rawDepths` contains depth projected onto the RGB image plane in meters before filling. The `scenes`, `sceneTypes`, `rawRgbFilenames` and `rawDepthFilenames` fields identify scenes and the original captures. The authors include camera parameters and depth projection code in the toolbox. [Labeled release and toolbox documentation](https://cs.nyu.edu/~fergus/datasets/nyu_depth_v2.html).

## Local inspection on 2026-11-30

`h5dump -H` confirmed the following HDF5 layouts in the configured labeled file. These are storage shapes as seen through HDF5, with a different axis order from the MATLAB presentation.

| Dataset | Shape | HDF5 type |
|---|---|---|
| `/images` | `1449 × 3 × 640 × 480` | Unsigned 8-bit integer |
| `/depths`, `/rawDepths` | `1449 × 640 × 480` | Little-endian 32-bit float |
| `/scenes`, `/rawRgbFilenames` | `1 × 1449` | HDF5 object reference |

A read of one pixel location at sample index 0 succeeded for all three image and depth arrays. The check established readability and field layout. No dataset quality measurements were performed.

## Projection geometry and real-data validation

The official page describes `rawDepths` as metric depth projected onto the RGB
image plane before filling. The toolbox's `project_depth_map.m` explains the
quantity more precisely: it unprojects depth-camera pixels, transforms their
points with the calibrated depth-to-RGB extrinsics, rounds their RGB image
coordinates, and z-buffers the original depth-camera Z values. Therefore a
`rawDepths` value is not RGB-camera axial depth, and treating it as such would
misplace geometry. [Official release description](https://cs.nyu.edu/~fergus/datasets/nyu_depth_v2.html), [toolbox projection source](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/project_depth_map.m), [depth-camera unprojection](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/depth_plane2depth_world.m), [depth-to-RGB transform](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/depth_world2rgb_world.m).

The adapter uses the toolbox RGB intrinsics and intersects each RGB pixel-center
ray with the plane at its stored depth-camera Z. It converts the resulting
point to Euclidean range from the RGB camera center. This retains a central
camera representation and accounts for the calibrated camera baseline. It
uses the native 480 × 640 grid, `rawDepths` rather than filled `depths`, and
stores `source_observed` separately. The toolbox's 10 m maximum is a clamp;
pixels at that maximum are conservatively excluded as censored. Zero and
non-finite depth are also invalid. No crop is applied.

As a full-release correspondence check, I inverted the released camera
projection for every finite `rawDepths` value in `(0, 10)` and selected the
nearest depth-camera pixel center. Across all 1,449 frames (304,610,651
projected pixels), each reconstructed depth-camera pixel reprojected through
the released extrinsics to the same rounded RGB pixel. The largest RGB
coordinate residual before rounding was 0.4514 px. This validates calibration,
pixel origin, and correspondence for the labeled projected grid; it does not
measure Kinect absolute depth accuracy or recover information lost to
rasterization and z-buffering.

The labeled `scenes` field disagrees with the parent directory in
`rawRgbFilenames` for 250 of 1,449 frames (102 distinct name pairs). The
adapter preserves both fields and uses the raw filename's parent as its
logical source hierarchy, rather than silently treating the two names as
equivalent. The scene/filename disagreement and official train/test mapping
remain unresolved; no split is inferred. The standardization crop in a legacy
formatter uses zero-based half-open `[45:471, 41:601]`; the toolbox projection
mask uses one-based inclusive bounds that convert to `[44:471, 40:601]`.
Their purpose is not established, so this adapter retains the full grid.

## Bounded measurement on 2026-11-30

Using `h5dump` with HDF5 axes `(sample, column, row)`, read paired 6 × 6 grids from `/depths` and `/rawDepths` at sample indices 0, 724 and 1448. Each grid started at column 41, row 45, with strides of 100 columns and 75 rows. All 108 filled entries were finite and positive. The raw grids contained 95 finite positive entries and 13 zeros. At positive raw entries, absolute raw-versus-filled differences exceeded 1 mm at 51 locations and 1 cm at four locations. This deterministic spot check documents differences within three samples. It cannot establish the full release's invalid-value rules, explain the differences, or assess calibration accuracy.

The standardized adapter and its local validation are described above. Absolute sensor accuracy, whether every nonzero sub-10 m value is an unaltered sensor observation, acquisition/license terms, and the official split mapping remain open. The RGB/depth projection correspondence is validated, but the metric accuracy of the Kinect measurements is not established by that check.

The supported-sample scope is the 1,449-frame labeled release whose projected
grid correspondence was checked above. This validates adapter geometry and
sample consistency, not Kinect absolute accuracy or a human completion
decision for the dataset.
