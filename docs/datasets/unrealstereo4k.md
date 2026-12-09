# UnrealStereo4K-Q

## Authoritative source information

The configured local copy is the quarter-resolution UnrealStereo4K-Q release:
960×540 RGB JPEGs and aligned left/right disparity maps as float32 NPY. Its
dataset card states that disparities are in quarter-resolution pixels and
that the published Q archive omits extrinsics. The current local raw tree also
contains per-frame `Extrinsics0` and `Extrinsics1` sidecars. Their origin is
not identified in the dataset card, so the adapter preserves their paths and
values in each standardized sample's provenance.

The original SMD-Nets supplement reports indoor and outdoor stereo baselines
of 0.20 m and 0.50 m respectively. The local per-frame transforms yield those
metric baselines; scene 00005 demonstrates that the baseline can vary within a
scene. Each transform file has a 3×3 intrinsic matrix on its first line and a
3×4 camera transform on its second. Paired cameras have equal intrinsics and
matching rectified orientations. Intrinsics at 3840×2160 are
`fx=fy=1920`, `cx=1920`, `cy=1080`; these scale by 1/4 to the Q image grid. The
camera centers place camera 1 along positive left-camera X, consistent with
positive left-reference disparity. Baseline is computed per frame from the
paired camera centers.

Sources: [UnrealStereo4K-Q dataset card](https://huggingface.co/datasets/fabiotosi92/UnrealStereo4K),
[SMD-Nets repository](https://github.com/fabiotosi92/SMD-Nets),
[SMD-Nets supplementary material](https://www.cvlibs.net/publications/Tosi2021CVPR_supplementary.pdf).

## Adapter and hierarchy

The adapter consumes `scene/Image0/frame.jpg`, `scene/Disp0/frame.npy`, and
the corresponding `Extrinsics0` and `Extrinsics1` calibration files. It
preserves the scene grouping beneath the `UnrealStereo4K-Q` release. `Image1`
and `Disp1` remain raw source data and are not published as separate
monocular samples. Scene `00008` is the 200-pair out-of-domain test scene.

For each pair the adapter computes axial depth as `Z = fx * baseline / d`,
then converts to Euclidean range along calibrated central pinhole rays. It
also retains `disparity_px` as an aligned source target. `curate` displays
metric Z-depth when geometry is valid, so nearby surfaces are red and distant
surfaces are blue in the Spectral palette. The metric point cloud uses the
canonical range and rays.

## Local inventory and validation

The local source tree contains 8,200 left RGB/disparity/calibration pairs
across scenes 00000–00008 at 960×540. Each target is finite float32 disparity
aligned with its left RGB, with paired camera calibration files. The official
training/validation/in-domain-test split covers the eight training scenes
(7,720/80/200); the remaining scene has 200 out-of-domain pairs.

Representative frames from each scene were checked for equal camera
intrinsics, matching rectified orientations, and a camera-1 baseline along
positive left-camera X. The observed baselines are 0.20 m or 0.50 m. On four
representative frames, local 9×9 grayscale patch matches between `Image0` and
`Image1` agreed with supplied positive `Disp0` disparity to median absolute
error 0.32–0.37 pixels over 61–75 textured points per frame. This supports
the sign and units used for triangulation; it is a local check rather than a
full independent accuracy benchmark. Human completion validation and a
quality coefficient have not been assigned.
