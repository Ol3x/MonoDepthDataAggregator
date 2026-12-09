# iBims-1 core raw

Koch, Liebel, Fraundorfer and Körner released this indoor benchmark for single-image depth evaluation. Manually obtain the core raw archive from the TUM dataset record, review its usage terms, and point the iBims-1 raw configuration at the directory containing the extracted m1455541 tree. The local acquisition date and license terms have not been independently verified. [TUM release record](https://mediatum.ub.tum.de/1455541)

## Source evidence and processing

The distributed core raw readme specifies undistorted 640 × 480 RGB, a uint16 depth PNG, per-image calibration and binary validity masks. The reference evaluator uses one-based pixel centers and axial depth. Its point coordinates are right, forward and up. For framework geometry, the adapter subtracts one from both principal-point coordinates and produces right, down and forward unit rays. It retains the native grid and RGB order. The source identifier is the relative RGB path under the configured raw root.

The raw readme's multiplication instruction conflicts with the scale that reproduces the released metric plane offsets. The adapter uses 50/65535 meters per stored code. It intersects positive depth with both author-supplied masks, following the evaluation code. It does not apply the legacy formatter's 0.1 m cutoff. Observation versus interpolation is unspecified. The original separate masks, plane annotations and edge images remain available by stem in the raw release. The adapter handles the core imagelist only. No train/test partition or room membership is inferred.

## Independent measurements

We reconstructed full-resolution points and compared them directly with the first released plane equation in each available floor and wall mask for three named images. For framework coordinates (x,y,z), we evaluated the absolute value of A*x+B*z-C*y+D over jointly valid pixels with plane label 1. The supplied normals were approximately unit length.

| Image | Plane | Pixels | Median absolute residual (mm) |
| --- | --- | ---: | ---: |
| corridor_01 | floor | 29,096 | 1.69 |
| corridor_01 | wall | 70,888 | 1.61 |
| office_01 | floor | 9,963 | 1.86 |
| office_01 | wall | 25,327 | 1.43 |
| kitchen_01 | wall | 11,402 | 0.79 |

The measurements check scale and projection against released annotations. They do not measure the scanner's absolute accuracy or establish performance across the whole benchmark.

## Run one image

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.ibims corridor_01 --check-only
```

To publish, replace `--check-only` with the confirmed mount arguments described in the README for the configured iBims-1 standardized directory. Repeating an identical conversion reuses the archive. Use `python -m ds_utils.browse iBims-1` to list published entries.

## Convert the core list

The adapter accepts several explicit stems or the full author-provided core
imagelist. It processes in order and stops at the first error. Published
archives before an error remain usable; rerun the same command after resolving
the problem. Identity-based publication reuses byte-identical samples and
reports conflicts without replacing existing files.

Start with a read-only conversion of the entire list:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.ibims --all --check-only
```

For publication, confirm the configured iBims-1 `std` mount with
`findmnt -n --nofsroot -T "$std" -o TARGET,SOURCE,FSROOT`, as described in
the README. Then pass the independently checked values:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.ibims --all \
    --expected-mount "$target" --expected-source "$source" --expected-mount-root "$fsroot"
```

Open the saved real sample through the standard browser to inspect aligned
RGB, Euclidean range and the full valid point cloud:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse iBims-1 --open m1455541/ibims1_core_raw/ibims1_core_raw/rgb/corridor_01.png
```

## Core-wide plane audit

From the checkout, run the read-only diagnostic on the configured extraction.
Supply one or more image stems to restrict the check. Each JSON line records
one image, the count of valid pixels, annotation issues, and per-plane median
and 95th-percentile absolute distances in millimeters. The calculation divides
by the plane normal's length. The command exits unsuccessfully if it detects
a missing equation for a labeled region or another input issue.

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.ibims_planes > planes.jsonl
```

The 2026-11-30 run read all 100 listed images. Of these, 96 had at least one
annotated plane. All 244 floor, wall and table equations had valid labeled
points, totaling 8,540,098 pixel-plane comparisons. Across the 244 plane
medians (each plane weighted equally), the median was 0.957 mm and the 95th
percentile was 2.148 mm. The highest median was 5.004 mm for wall label 5 of
corridor_03 (49,272 valid pixels, within-plane 95th percentile 16.518 mm).
These results characterize annotated planar regions. Surfaces without plane
annotations and absolute sensor accuracy remain outside this check.

The supported-sample scope is the full 100-image iBims-1 core raw list audited
above. This evidence supports the standardized core samples; it is not a human
completion validation for other iBims releases or annotations.
