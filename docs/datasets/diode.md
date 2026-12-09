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

## Fitting single-axis rotations from RGB

For one pair of crops, `--fit-rotation` uses the RGB matches above and assumes a rectilinear camera, a shared principal point at (512, 384) and a pure rotation about the selected axis. It searches active focal lengths from 256 through 4096 pixels in steps of four. For each focal length, it estimates rotation as the median change in bearing along the active coordinate, then scores that candidate by the median 2D pixel error over all matches. It rejects a solution indistinguishable from a grid endpoint. Pitch constrains only `fy`, and yaw only `fx`. The fit reads neither depth nor filename angles.

From the checkout, fit the indoor training pair and apply its pitch estimate to a different outdoor validation scan:

```bash
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors_100"
val="$raw/val/val/outdoor/scene_00022/scan_00193/00022_00193_outdoor_000"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "${train}_000.png" "${train}_020.png" pitch --fit-rotation
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py "${val}_000.png" "${val}_020.png" pitch 19.842612 --fy 1332 --rgb-matches
```

Measured on 2026-11-30. Both fits used train/indoors scene 00000 scan 00000. Both transfer checks used val/outdoor scene 00022 scan 00193 with the training parameters frozen. The source and target suffixes are given in the correspondence table above.

| Axis | Indoor fitted focal (px) | Indoor fitted angle (°) | Indoor median error (px) | Indoor within 2 px | Outdoor median error (px) | Outdoor within 2 px |
|---|---:|---:|---:|---:|---:|---:|
| Pitch | 1332 | 19.842612 | 0.19 | 16/17 | 0.37 | 87/89 |
| Yaw | 1852 | 14.579010 | 21.76 | 3/31 | 12.03 | 2/109 |

Pitch transfer supports subpixel median registration for these textured corners. Focal length and angle trade off. For example, fitting the outdoor validation pitch pair itself gave 1316 px and 20.074187°, also with 87/89 within two pixels. The angle digits above allow replay of the grid score. Yaw has large residuals even on the training pair, leaving horizontal calibration unresolved. Crop-generation evidence or a more general rotation model checked across scans is still needed. This RGB-only experiment establishes neither the depth quantity nor metric scale.

## Transferring a coupled rotation across scans

The `fit-3d` diagnostic tests whether two ordered crops share a scanner center and can be registered by one rotation with fixed rectilinear intrinsics. Supply both focal lengths in pixels or a horizontal and vertical field of view with `--fov-deg`. Both forms assume zero-based principal point (512, 384). It converts matched RGB corners to unit bearings and fits a proper 3D rotation by least squares on the directions. Starting with all matches, it runs up to five fits. Each refit uses corners whose last pixel error was at most the larger of two pixels and the median plus three median absolute deviations. The printed matrix acts on a source column vector in the framework camera axes. Both summary scores include every original match. The optional test pair uses the fitted matrix directly.

From the repository root, replay the fit on the indoor training scan and score the outdoor validation scan:

```bash
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors"
val="$raw/val/val/outdoor/scene_00022/scan_00193/00022_00193_outdoor"
micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py \
  "${train}_100_000.png" "${train}_120_000.png" fit-3d --fx 1332 --fy 1332 \
  --test-pair "${val}_000_000.png" "${val}_020_000.png"
```

Measured on 2026-11-30. Each row fits its own rotation to the same 31 training matches and applies it to the same 109 validation matches. The square-pixel candidate takes its focal length from the earlier vertical pitch fit. Both scans had already been used to evaluate single-axis models.

| Fixed fx, fy (px) | Training median (px) | Training within 2 px | Transfer median (px) | Transfer within 2 px |
|---|---:|---:|---:|---:|
| 886.81, 927.06 | 5.50 | 8/31 | 6.52 | 12/109 |
| 1241.534, 1297.884 | 0.86 | 19/31 | 0.90 | 84/109 |
| 1332, 1332 | 0.37 | 27/31 | 0.53 | 107/109 |

We froze the 1332-pixel candidate and its indoor training rotation for two additional horizontal pairs. In each scan we used the first available pair with the last filename field 000 and a positive step of 20 in the preceding field. Train/outdoor scene 00007 scan 00082 (010_000 → 030_000) gave 0.43 px median and 76/77 within two pixels. Val/indoors scene 00019 scan 00183 (040_000 → 060_000) gave 0.50 px median and 31/37 within two pixels.

A coupled rotation predicts these horizontal steps across three other scans at subpixel median error. Distinctive corners cover only textured overlap, and the experiment holds the principal point fixed. Other viewing elevations, unique release intrinsics, the stored depth quantity and absolute metric scale remain unverified. DIODE metric publication remains gated.

## Testing axial depth against range at matched corners

On 2026-12-01 we applied the frozen training rotation and the 1332 px focal lengths from the preceding experiment to the same three transfer pairs. Add `--compare-depth` to the preceding `fit-3d --test-pair` command to reproduce the first row. Both depth hypotheses use the same integer RGB corner centers. A pair enters the comparison if reprojection error is at most two pixels, both source masks accept their respective pixels, both scalars are finite and positive, and the predicted axial ratio differs from one by more than 2.5%.

For a point viewed from a common scanner center, the expected target/source range ratio is one. The expected axial ratio is target unit-ray Z divided by source unit-ray Z. For each hypothesis the tool reports the median of `abs(observed_ratio / expected_ratio - 1)`.

| Split / domain | Scene / scan | Source → target | Registered and depth-valid | Compared | Range discrepancy | Axial discrepancy |
|---|---|---|---:|---:|---:|---:|
| val / outdoor | 00022 / 00193 | 000_000 → 020_000 | 102 | 62 | 5.280% | 0.105% |
| train / outdoor | 00007 / 00082 | 010_000 → 030_000 | 70 | 37 | 4.475% | 0.037% |
| val / indoors | 00019 / 00183 | 040_000 → 060_000 | 31 | 19 | 4.150% | 0.499% |

These measurements favor axial depth at the sampled textured corners at elevation field 000. A pixel of registration error near a depth discontinuity can select a different surface. A common scale factor cancels from the ratios, so absolute units still require independent evidence. Release-specific intrinsics and the pixel-center convention also remain open.

## Checking the published fields of view

The local `intrinsics.txt` and the authors’ devkit file at commit `3642aee` have identical bytes (SHA-256 `ba3c845f0ca40173196bcdf8ce66b03be431840b077665bf85172f156b930b02`). This identifies a public source for the note. The extraction's archive version and acquisition history remain unknown. An author also confirms that crops from a scan share an optical center and that the filenames encode azimuth and elevation. [Devkit calibration](https://github.com/diode-dataset/diode-devkit/blob/3642aee3cfa23ab842feb26f8baaa9cdfd6fb852/intrinsics.txt), [author’s explanation of scan pose](https://github.com/diode-dataset/diode-devkit/issues/4#issuecomment-565093631).

A devkit issue reporter estimated a 42.3° × 32.4° field of view by fitting surfaces assumed to meet at right angles. We tested this independent estimate and the paper’s 60° × 45° angles using RGB registration alone. For a nominal symmetric rectilinear field spanning the native grid, the diagnostic uses `fx = 512 / tan(horizontal_angle / 2)` and `fy = 384 / tan(vertical_angle / 2)`, with angles in radians for the tangent. The test holds the principal point fixed at (512, 384). [Issue reporter’s measurement](https://github.com/diode-dataset/diode-devkit/issues/20), [technical report, section 3.2](https://arxiv.org/pdf/1908.00463).

On 2026-12-01 we fitted one rotation per candidate using the 31 training matches above. For each validation domain we then used the next scan after the previously tested scan, taking its first available horizontal +20 pair at elevation field 000. All matched RGB corners count in the score.

| Validation domain, scene/scan | Source → target | Matches | 60° × 45° median error | Within 2 px | 42.3° × 32.4° median error | Within 2 px |
|---|---|---:|---:|---:|---:|---:|
| Indoor, 00020/00184 | 050_000 → 070_000 | 22 | 5.83 px | 0/22 | 0.52 px | 22/22 |
| Outdoor, 00022/00194 | 030_000 → 050_000 | 101 | 6.19 px | 12/101 | 0.49 px | 98/101 |

The narrower angles predict matched corners more closely on both scans. Nearby focal lengths can produce similar results. The pixel-center convention, exact release calibration, crop-generation code and absolute depth scale remain open.

To replay from the checkout with the configured extraction:

```bash
export XDG_CACHE_HOME=/tmp/mdda-session-cache OPENBLAS_NUM_THREADS=1
raw=$(micromamba run -n monodepth-data-aggregator python -c 'from config import dataset_paths; print(dataset_paths["DIODE"]["raw"])')
train="$raw/train/train/indoors/scene_00000/scan_00000/00000_00000_indoors"
indoor="$raw/val/val/indoors/scene_00020/scan_00184/00020_00184_indoors"
outdoor="$raw/val/val/outdoor/scene_00022/scan_00194/00022_00194_outdoor"
for angles in "60 45" "42.3 32.4"; do
  read -r h v <<< "$angles"
  for pair in indoor outdoor; do
    if [[ $pair == indoor ]]; then
      a="${indoor}_050_000.png"; b="${indoor}_070_000.png"
    else
      a="${outdoor}_030_000.png"; b="${outdoor}_050_000.png"
    fi
    micromamba run -n monodepth-data-aggregator python tools/check_diode_overlap.py \
      "${train}_100_000.png" "${train}_120_000.png" fit-3d --fov-deg "$h" "$v" --test-pair "$a" "$b"
  done
done
```

## Current canonical adapter and remaining uncertainty

The adapter preserves the original split/domain/scene/scan hierarchy and the
provided validity mask. It treats the released positive depth values as metric
axial Z and converts them to Euclidean range using per-pixel unit rays. The
FARO source and DIODE paper establish metric range measurements, while local
matched-corner depth ratios across three independent train/validation pairs
favor axial depth over radial range. RGB corner transfer across separate scans
supports a square-pixel focal length near 1332 px with principal point (512,
384) for this local extraction.

This camera candidate conflicts with the official devkit intrinsics
(886.81/927.06 px) and the paper's stated 60° × 45° crop FOV. The local RGB
transfer measurements favor the narrower candidate, but do not settle the
exact crop-generation calibration or pixel-center convention. The adapter
records the selected model and the conflict in each sample's provenance. Treat
DIODE outputs as using an evidence-based local camera hypothesis pending
resolution of that discrepancy; do not treat dataset completion as maintainer
validated.

On 2026-12-03, 605 of the 26,229 locally indexed train/validation samples were
published successfully with zero standardization errors. Processing was
stopped at the user's request; 25,624 remain unprocessed. The first ten
published archives were reopened, validated and matched exactly against fresh
conversions of their raw RGB, depth and mask inputs. Current incremental counts
are available from `python -m curate --status`.
