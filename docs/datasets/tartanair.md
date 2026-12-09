# TartanAir V1

## Source format and geometry

The configured local extraction is TartanAir V1, arranged as
`environment/{Easy,Hard}/trajectory` with left RGB, depth, and pose streams.
The adapter uses the left camera only and preserves environment, difficulty,
and trajectory as the curation hierarchy. The official V1 data note specifies
640×480 RGB PNGs, pinhole intrinsics `(fx, fy, cx, cy) = (320, 320, 320, 240)`,
depth in meters, and `tx ty tz qx qy qz qw` camera poses in the NED frame. It
describes NPY depth as 16-bit, while the inspected local NPY arrays are
float32; the adapter validates the actual local dtype and shape. [Official
TartanAir data format](https://github.com/castacks/tartanair_tools/blob/master/data_type.md)

The adapter treats source depth as camera-plane axial Z and transforms it to
Euclidean range along the stored unit rays. A local stereo correspondence
check on `abandonedfactory/Easy/P000/000100` found 165 RGB matches; for the best
20, median error against stereo-derived Z was 0.38%, compared with 6.80% for
radial range. The official AirSim documentation distinguishes planar camera-Z
depth from perspective ray distance. [AirSim depth types](https://microsoft.github.io/AirSim/image_apis/#depthplanar-and-depthperspective)

Values that are non-finite, non-positive, or at least 1,000 m are marked
invalid to exclude far-sky sentinels. Source pose values are retained in
metadata with their NED frame and xyzw quaternion ordering. Dynamic scene
objects may move independently of the camera trajectory, as described in the
TartanAir paper; this adapter does not infer extra motion masks.
[TartanAir paper](https://arxiv.org/abs/2003.14338)

## Local processing

On 2026-12-03, the first 10 samples from the sorted local inventory were
standardized and published with zero failures. Their saved arrays and metadata
were read back and matched exactly against fresh conversions from the raw
files. The full local inventory contains 306,637 left RGB identities. The
remaining 306,627 are unprocessed. TartanAir is included in
`config_local.example.py`; the active local config is managed outside this
repository and still needs its `TartanAir` path entry for the main `curate`
application to include this dataset.
