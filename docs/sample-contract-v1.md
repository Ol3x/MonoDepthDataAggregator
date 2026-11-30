# Canonical sample contract v1 draft

This is a draft contract for aligned monocular RGB and metric depth. The
scalar reference in `ds_utils.geometry` implements the rectified pinhole
equations and calibration updates for crops and resizing. The validator in
`ds_utils.sample` checks the spatial array fields. The draft writer stores
one validated sample at a time. Adapter integration remains pending. Existing
legacy standardized files have no v1 designation.

## Sample fields

| Field | Shape and type | Meaning |
|---|---|---|
| `rgb` | `H × W × 3`, float32 | Red, green, blue channels in `[0, 1]`, finite. Unsigned 8-bit source RGB maps to `value / 255` without a transfer-function change. Record any other color processing. |
| `range_m` | `H × W`, float32 | Euclidean distance in meters from the camera origin along the corresponding ray. Positive and finite at geometry-valid pixels. Use NaN for missing or unusable range. |
| `rays` | `H × W × 3`, float32 | Finite directions in camera coordinates with positive Z and an L2 norm within an absolute tolerance of `1e-6` of one, including at pixels with missing range. |
| `geometry_valid` | `H × W`, bool | Whether metric range is available and usable for geometry. A sample may contain zero valid pixels. |
| `source_observed` | `H × W`, bool, optional | Whether source evidence records an observation mapped to that pixel. It may differ from `geometry_valid` and carries no guarantee that the stored range equals the source measurement. Omit when unknown. |
| `depth_filled` | `H × W`, bool, optional | Whether the depth was supplied by filling an unobserved location, when that distinction can be established. Record interpolation or other preprocessing separately. |

`H` and `W` are positive. All spatial fields share the same grid. `geometry_valid`
is false exactly where `range_m` is NaN. When both provenance masks are supplied,
a filled pixel must be unobserved. Either provenance mask can be true at a pixel
whose range was deemed unusable. Semantic or instance labels and other optional
annotations need documented identities and alignment. Minimum valid coverage and
other quality thresholds belong to curation.

Each sample carries schema version `1`, dataset and release identity, a stable
release-scoped source sample ID, the documented logical hierarchy where available,
and the adapter version and preprocessing parameters. Retain source field and
record references relative to the configured raw root. Record source fingerprints
where feasible. Missing hierarchy stays unknown. No world pose is implied by the
camera coordinates. Pose, when available, needs an explicit convention and frame
identifier before it can be used by a consumer.

## Array validation

Call `ds_utils.sample.validate_sample_arrays` with the field names as keyword
arguments. It reads NumPy arrays without modifying them and raises `ValueError`
with the affected field name when a check fails. It accepts strided and read-only
arrays and float32 values in either byte order. Supply validity as explicit
boolean arrays. Omit optional provenance masks when their meaning cannot be
established.

Successful validation covers shape, dtype, numerical bounds, unit ray norms and
the relationships between depth and masks. Verifying RGB channel order, metric
units, alignment, ray correspondence to intrinsics, and provenance metadata
requires separate evidence.

## Draft archive

`ds_utils.writer.write_sample` takes the spatial arrays as keyword arguments
plus a `metadata` dictionary. Supply these eight metadata fields.

| Field | Value |
|---|---|
| `dataset`, `release`, `source_id` | Nonempty strings. The three values form the stable sample identity. The source ID identifies the record within the release. |
| `source_path` | Normalized, relative POSIX file path below the configured raw root. It is stored as provenance. The writer never opens the source. |
| `hierarchy` | Ordered list of original logical grouping names, from highest to lowest level. Use an empty list when the grouping is unknown or there are no intermediate levels. |
| `adapter_version` | Nonempty string identifying the code that prepared the arrays. |
| `intrinsics` | Object with finite numeric `fx`, `fy`, `cx` and `cy` on the standardized grid. Focal lengths are positive. |
| `preprocessing` | Object with string keys and finite JSON values describing the effective parameters, including any seed. Use an empty object when there are no parameters. |

The uncompressed ZIP contains `metadata.json`, with the above fields and
`schema_version: 1`, and one `.npy` entry per supplied spatial field. The arrays
use NPY v1.0, C order, little-endian float32 or boolean. Optional masks are
omitted when unknown. Consumers can inspect archive entries with
`zipfile.ZipFile` and load arrays with `numpy.load(..., allow_pickle=False)`.
The filename is the SHA-256 hex digest of the compact, ASCII-escaped JSON list
`[dataset, release, source_id]` followed by `.zip`. The filename uses only
identity and the hierarchy is recorded in the archive.

Pass an existing `std` directory and supply every configured raw root and the
confirmed mount point, source and filesystem root. The writer runs the Linux
storage preflight with a budget for the archive payload and 64 KiB of overhead.
It holds the verified directory open and builds and syncs an anonymous file on
that filesystem. The archive becomes visible through a single hard link. The
writer syncs the directory before returning the published path.

Repeating the same write compares the new archive bytes with the existing
archive and reuses the existing file when they match. Files with changed
content, corruption or incompatible directory entries raise
`SampleConflictError` and are preserved for inspection. Array layout, byte order,
and JSON key order are normalized. A retry needs enough space to build a
candidate archive. A process exit before linking leaves no child file. After
linking, a complete link may already be visible if the directory sync failed
or was interrupted. Retry the same write to complete the sync.

Use a stable, writer-managed output directory on a Linux filesystem with
`O_TMPFILE`, hard links and directory sync. Keep mounts, configured raw roots
and input arrays stable throughout the call. The writer checks that the
destination still identifies the verified directory before and after
publication. If an administrator moves the directory mid-write, inspect the
original directory for a complete archive before retrying. Power-loss recovery,
large-directory scaling, source fingerprints, additional annotations and
cross-runtime byte stability remain to be verified. Numeric array checks and
calibration field validation do not establish the sample's real-world metric
scale or alignment.

## Camera coordinates and pixel centers

The origin is the optical center. The right-handed camera coordinates are +X
image-right, +Y image-down and +Z camera-forward. Array indexing is `[row, col]`.
Integer coordinates denote pixel centers, with `(col=0, row=0)` at the first
pixel center.

For a rectified, zero-skew pinhole camera, record `fx`, `fy`, `cx`, `cy` in pixels
in this convention and on this grid. Focal lengths are positive. Normalize the
direction `((col - cx) / fx, (row - cy) / fy, 1)` to obtain the corresponding ray.
For finite positive axial depth `z` in this same camera frame, `range_m = z / ray_z`
and `point = range_m * ray`. An integer crop removes `left` columns and `top` rows
from the start, so `cx` decreases by `left` and `cy` by `top`. Apply the same
crop to RGB, depth, ray and annotation grids. Ray coordinates may be evaluated at
subpixel positions. The reference expects the caller to handle image bounds.

An adapter must establish the source pixel origin and depth quantity before
conversion. Uncalibrated data, unknown metric scale, relative depth, unconverted
disparity, unrectified imagery and non-pinhole cameras are outside this initial
profile.

## Resize calibration

For a full-image resize, `PinholeIntrinsics.resized` takes source and target
shapes as `(height, width)` and maps the outer pixel boundaries between grids.
On each axis, with `scale = target_size / source_size`, a source pixel
coordinate `p` maps to `(p + 0.5) * scale - 0.5`. Scale the focal length by
the corresponding axis scale and map the principal point with the same formula
as any source coordinate. This maintains the ray direction at corresponding
positions. A one-pixel target axis samples the source axis midpoint under
this convention. [ONNX Resize v19 half-pixel coordinate mapping](https://onnx.ai/onnx/operators/onnx__Resize.html#resize-19).

For crop followed by resize, call `cropped` first and pass the cropped image
shape to `resized`. Evaluate rays on the target grid using the adjusted
calibration. RGB, depth and masks must use the same grid mapping. Their sampling
kernels, treatment of invalid or unobserved depth, and resulting alignment
require separate validation before adopting a resize in an adapter.

Follow the [environment setup](../README.md#install-and-test), then run the
scalar contract tests from the repository root with
`mamba run -n monodepth-data-aggregator python -m unittest discover -s tests -p test_geometry.py -v`.
