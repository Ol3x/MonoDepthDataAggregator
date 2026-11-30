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

## Projection evidence and unresolved conventions

The local `camera_params.m` has the same four RGB intrinsic values as the reference adapter. This confirms the values present in the files, while their application to the labeled pixel grid still needs validation.

The release page describes projected metric depth and inpainted depth. The authors' toolbox source, read via a public mirror on 2026-11-30, shows two relevant conventions. `rgb_plane2rgb_world.m` uses one-based pixel coordinates, uses its input depth as Z, and returns a Y-up point cloud. `undistort.m` subtracts one from MATLAB indices when applying the intrinsics. The first routine illustrates how the toolbox interprets a depth image for reconstruction. It does not independently establish the labeled file's exact pixel origin. [Release page and official toolbox archive](https://cs.nyu.edu/~fergus/datasets/nyu_depth_v2.html), [toolbox RGB back-projection source](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/rgb_plane2rgb_world.m), [toolbox undistortion source](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/undistort.m).

`depth_plane2depth_world.m` uses the converted sensor depth as depth-camera Z. `project_depth_map.m` chooses pixel locations by transforming those points into the RGB camera frame and projecting them. It writes values from the sensor-depth array at those locations. If the labeled release uses that projection path, its stored values represent depth-camera axial distances on the RGB grid, with a potential difference from RGB-camera Z. The labeled file's exact preparation path was not established in this audit. An adapter needs independent evidence before interpreting either field as exact RGB-camera Z and applying the [v1 geometry draft](../sample-contract-v1.md). [Toolbox depth-camera back-projection source](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/depth_plane2depth_world.m), [toolbox projection source](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/project_depth_map.m).

The reference adapter uses zero-based half-open `[45:471, 41:601]` (426 × 560). The toolbox projection mask uses the same numbers as one-based inclusive intervals, equivalent to zero-based `[44:471, 40:601]` (427 × 561). They describe different regions. The source of the reference crop, its intended use and any eventual standardization crop remain open. Official split mapping, label alignment and reuse terms also remain open. [Toolbox projection mask source](https://raw.githubusercontent.com/jjhartmann/Toolbox-NYU-Depth-V2/master/get_projection_mask.m).

## Bounded measurement on 2026-11-30

Using `h5dump` with HDF5 axes `(sample, column, row)`, read paired 6 × 6 grids from `/depths` and `/rawDepths` at sample indices 0, 724 and 1448. Each grid started at column 41, row 45, with strides of 100 columns and 75 rows. All 108 filled entries were finite and positive. The raw grids contained 95 finite positive entries and 13 zeros. At positive raw entries, absolute raw-versus-filled differences exceeded 1 mm at 51 locations and 1 cm at four locations. This deterministic spot check documents differences within three samples. It cannot establish the full release's invalid-value rules, explain the differences, or assess calibration accuracy.

The reference adapter derives an observation mask from `rawDepths > 0` while storing geometry derived from the filled field. Preserve those meanings separately. The scalar reference has been verified on analytic fixtures. NYU visual alignment, metric geometry and conversion remain unverified, and the legacy formatter requires dependencies unavailable in this environment.
