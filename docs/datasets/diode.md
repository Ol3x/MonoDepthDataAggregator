# DIODE

## Release and acquisition

The authors provide indoor and outdoor depth crops from FARO scanner panoramas. The public depth archives cover training and validation. The project website lists their checksums, separate normal archives, citation and MIT license. For manual acquisition, select a DIODE Depth archive, verify its published MD5, extract locally and point the DIODE raw configuration to the containing directory. Acquisition date and archive checksum for the inspected local extraction are unknown. [Official release](https://diode-dataset.org/)

## Source conventions

The paper describes rectified 1024 × 768 crops, robust averaging of neighboring returns, zero for absent returns, automatic rejection of outliers and extra manual validation masks. Its revised release uses 60° horizontal and 45° vertical fields of view. Glass and moving subjects can cause disagreement between appearance and measured surfaces. A scan corresponds to a single scanner position, with multiple views captured there. [Technical report, section 3.2](https://arxiv.org/pdf/1908.00463)

## Local inspection

One lexicographically first crop from each of the four split/domain combinations was inspected. Each RGB PNG has an aligned float32 depth array of shape (768, 1024, 1) and float32 binary mask of shape (768, 1024). The paths follow `split/split/domain/scene/scan`. Three of the four crops contain positive values at rejected pixels. Preserve the supplied mask when interpreting these files. This sample does not establish rejection prevalence across DIODE.

The local intrinsics note gives fx=886.81, fy=927.06, cx=512, cy=384. The legacy formatter treats depth as axial. Neither the pixel-center origin nor the association between this note and the extracted archives has been independently established.

## Reproducing the overlap check

From the checkout, use the project environment and a configured local extraction.

```bash
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
scan="$raw/train/train/indoors/scene_00000/scan_00000"
a="$scan/00000_00000_indoors_100_000.png"
b="$scan/00000_00000_indoors_100_020.png"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "$a" "$b" pitch 20
```

The diagnostic projects every fourth source pixel in each dimension through a hypothesized rotation about the scanner center and samples the nearest target pixel. RGB mean absolute error uses the overlap. The scalar comparison uses jointly valid positive returns whose predicted axial change exceeds 2.5%. Range predicts equal scalars. Axial depth predicts their ratio from the rotated ray. The two comparisons use identical pixels within each run.

With the note's intrinsics, the pair above yielded RGB MAE 13.97/255 and 17,580 discriminating pixels. Median relative discrepancies were 3.72% for range and 1.55% for axial depth. Scaling both focal lengths by 1.4 yielded RGB MAE 6.60/255 and discrepancies of 3.15% and 0.054% on 6,750 pixels. Changing focal length changes the overlap. This sensitivity check provides neither a calibration estimate nor release-wide validation. The filename-derived rotation, intrinsics, pixel centers and stored depth convention need verification across independently registered views before metric publication.

## Independent RGB correspondence check

The `--rgb-matches` option compares camera hypotheses on a fixed set of pixel pairs. It reads only the two PNGs. In each image it selects the strongest textured corner in each 32 × 32 tile, using the smaller eigenvalue of the 5 × 5 gradient structure tensor (minimum 100 on 8-bit luminance). It compares mean-centered, unit-normalized 15 × 15 luminance patches across the two images. A match must be the best in both directions, with correlation at least 0.90 and a margin of at least 0.04 over each runner-up. Fewer than eight matches produces an error. Reprojection error is the Euclidean distance in pixels from the predicted target pixel to its matched center. Every accepted match counts, including false matches and predictions outside the crop.

With the `a` and `b` paths from the preceding example, run both candidate focal lengths on the same pair.

```bash
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "$a" "$b" pitch 20 --rgb-matches
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "$a" "$b" pitch 20 --rgb-matches --fx 1241.534 --fy 1297.884
```

Measured on the local extraction on 2026-11-30. Each row identifies the split, domain, scene, scan and the final two filename fields for its source and target. The two error columns use the local note and its 1.4× focal-length variant, respectively. Both assume the principal point (512, 384) on the zero-based image grid and the indicated positive single-axis rotation.

| Split / domain | Scene / scan | Source → target | Rotation | Matches | Note median (px) | 1.4× median (px) |
|---|---|---|---|---:|---:|---:|
| train / indoors | 00000 / 00000 | 100_000 → 100_020 | pitch 20° | 17 | 137.88 | 8.28 |
| train / outdoor | 00007 / 00082 | 010_000 → 010_020 | pitch 20° | 57 | 136.38 | 8.15 |
| val / indoors | 00019 / 00183 | 010_000 → 010_020 | pitch 20° | 42 | 138.25 | 8.18 |
| val / outdoor | 00022 / 00193 | 000_000 → 000_020 | pitch 20° | 89 | 137.58 | 8.19 |
| train / indoors | 00000 / 00000 | 100_000 → 120_000 | yaw 20° | 31 | 156.26 | 36.70 |
| val / outdoor | 00022 / 00193 | 000_000 → 020_000 | yaw 20° | 109 | 150.88 | 32.15 |

Neither hypothesis predicted any of these matches within two pixels. Pure pitch tests the vertical focal length and pure yaw tests the horizontal focal length under the assumed rotation and principal point. These six pairs cover four scans. Distinctive patches favor textured regions and some matches can be spurious. The filename angles and rotation axes still need independent confirmation. The measurements do not identify a unique camera calibration, a depth convention or a metric scale. DIODE metric publication remains gated.
