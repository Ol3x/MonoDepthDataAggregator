# Structured3D

## Source format

The adapter consumes perspective `full` renders from the manually acquired
Structured3D release. The official data organization describes `depth.png` as
unsigned 16-bit millimeters with zero for missing depth, and `camera_pose.txt`
as global camera position, view direction, up direction and horizontal and
vertical half-FOV values. The official format is documented in the
[Structured3D data organization guide](https://github.com/bertjiazheng/Structured3D/blob/master/data_organization.md).

Only `rgb_rawlight.png`, `depth.png` and `camera_pose.txt` are required. The
adapter interprets depth as camera axial Z and converts it to Euclidean range
using the calibrated pinhole ray length. The ray directions use +X right, +Y
down, +Z forward. Panoramic renders and other render configurations are not
included.

## Independent geometric check

For the first ten local frames in collection 00, depth was compared with
camera-coordinate planes from each image's `layout.json`. The layout polygons
were rasterized, and the expected axial depth was calculated from each plane's
normal, offset and the documented FOV. The median relative residual across
usable plane regions was 1.0% to 8.6% per frame. The variation is consistent
with layout annotation rasterization and plane boundaries, but this is a
limited check; it does not establish accuracy across all scenes or releases.

## Scope and limitations

- The configured raw tree currently contains 78,463 perspective full RGB
  frames across collections 00–17.
- The standardizer processes every indexed frame when run without `--limit`.
- RGB/depth pixel correspondence and calibrated perspective geometry are
  assumed from the paired official render files; no resizing or cropping is
  performed.
- Remaining collection-wide and scene-wide geometry validation has not been
  completed. No human completion validation or quality coefficient is
  assigned.
