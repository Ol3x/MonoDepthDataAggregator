# WMGStereo

WMGStereo is a large synthetic stereo dataset with Flying, Indoor and Nature
categories. The local raw release contains 163,396 left-camera RGB frames in
1280 × 720 grids. The unified `standardize` command processes all discovered
frames. A deterministic 300-frame subset (100 per category) is the adapter's
scientifically audited support cohort; other successfully converted frames
remain unverified. The authors' repository and dataset card describe RGB,
disparity, sky and matchability masks, with per-camera intrinsics, poses and
image size in NPZ files. [Dataset repository](https://github.com/princeton-vl/InfinigenStereo),
[Hugging Face release](https://huggingface.co/datasets/princeton-vl/WMGStereo),
[paper](https://arxiv.org/html/2504.16930).

## Geometry and evidence

The official Infinigen annotation documentation defines `K` as pinhole
intrinsics, `T` as camera-to-world, and camera axes as right, down and forward.
The release provides separate `camera_0` and `camera_1` views. Its author
utility derives axial Z as `fx × baseline / disparity`; the paper describes
stereo baselines in meters. [Infinigen ground-truth annotations](https://github.com/princeton-vl/infinigen/blob/main/docs/source/GroundTruthAnnotations.md),
[author stereo utilities](https://github.com/princeton-vl/InfinigenStereo/blob/main/util_scripts.py).

The adapter keeps camera 0's RGB grid. It reconstructs axial Z from the
measured camera 1 translation in camera 0 coordinates, then converts that to
Euclidean range along a normalized pinhole ray. Source disparity and camera
arrays stay at native resolution. Sky, nonfinite disparity and nonpositive
disparity are invalid. The released `valid_*.png` map describes right-view
stereo correspondence/occlusion; it is not used to invalidate left-view
rendered geometry. No range cutoff or interpolation is applied. The source
frame path and complete category/subset/seed-group/scene hierarchy are retained.

An independent projective audit used 240,000 sampled pixels over all three
categories. Reconstructed points were transformed from camera 0 through the
released camera-to-world poses into camera 1 and reprojected. Horizontal
disparity residuals were below 0.00046 pixels at the 99th percentile in each
category, with maximum vertical residual below 0.00053 pixels. This supports
the disparity equation, camera pose convention and metric scale for the
sampled scenes; it does not measure renderer accuracy or every frame.

The paper reports Indoor baselines sampled from 0.04–0.4 m, while two local
camera files measure 0.0311 m and 0.0334 m. These measured baselines still
reproject their released disparities consistently, so the adapter preserves
the calibrated values. Some Nature poses have a few micrometers of residual
off-axis translation; their reprojection residuals remain subpixel. Those
small release/documentation differences are recorded rather than rounded or
silently rejected.

## Convert and resume

Run a deterministic read-only subset audit:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.wmg_stereo \
    --check-only --limit-per-category 100
```

To publish to the configured path, first confirm its current mount with
`findmnt -T "$std" -o TARGET,SOURCE,FSROOT`, then supply those values as
`--expected-mount`, `--expected-source` and `--expected-mount-root`:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.wmg_stereo \
    --limit-per-category 100 \
    --expected-mount "$target" --expected-source "$source" \
    --expected-mount-root "$fsroot"
```

The selected frames are determined by seed 42 over the sorted source list.
Use `--category` to select one or more categories and `--seed` to change the
selection. Publishing is resumable: identities are source-relative, identical
retries reuse archives, and conflicting content is reported. Remove the limit
to process all discovered frames. The output preflight verifies the mount and
raw-root separation before writing.

Browse the published hierarchy or open a sample by its source ID:

```bash
micromamba run -n monodepth-data-aggregator python -m ds_utils.browse WMGStereo
```

This command is a bounded adapter audit. The unified `standardize` command
processes the full configured source release incrementally, preserves the
source hierarchy, and records supported cohort members separately from
unverified conversions. Check available storage before processing the full
release; the standardizer reserves 30 MB per source as a capacity estimate.

The supported-sample cohort is the deterministic 300-frame subset produced
from sorted source paths with seed 42, selecting 100 frames from each of
Flying, Indoor and Nature. Samples outside that cohort remain unverified until
the validation scope is extended. A complete successful source pass and
evidence for remaining limitations are required before nominating the release
for human completion validation.
