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
