# IRS

## Source format and geometry

The local IRS release contains left and right 960×540 PNG images, per-left
disparity EXR (`d_XXXXX.exr`) and surface-normal EXR (`n_XXXXX.exr`) files. The
official project README gives focal lengths of 480 pixels in both axes and a
0.1 m stereo baseline. Its data loader treats the disparity EXR as the
disparity target, and its EXR reader selects the `G` channel for single-channel
files. See the [official IRS project](https://github.com/HKBU-HPML/IRS) and its
[data loader](https://github.com/HKBU-HPML/IRS/blob/master/dataloader/IRSLoader.py).

The adapter reads the left RGB image and `G` channel disparity. It computes
axial depth as `Z = fx * baseline / disparity`, then converts it to Euclidean
range using the central pinhole-ray length. Non-finite or non-positive
disparities are invalid. The right image and normal map are preserved in raw
storage and are not needed to publish a sample.

The official source gives `fx` and `fy` but no principal-point field. This
adapter assumes the stereo camera is centered on the 960×540 image at
`(cx, cy) = (480, 270)`; this assumption is recorded in standardized
intrinsics and remains a dataset-level calibration limitation.

## Independent geometric check

For the first ten local frames, reconstructed depth surface normals were
compared with the paired source normal EXRs on pixels with valid depth and
small local depth changes. After accounting for the source normal axis signs
`(-X, +Y, -Z)`, the median absolute normal dot product was 0.914 for each
frame. Absolute dot is used because the source normals do not have a consistent
front/back orientation. This supports the disparity-to-depth geometry on the
checked frames but does not validate all sequences or all scene content.

## Scope and limitations

- The configured raw tree currently indexes 87,032 left-image identities.
- The first 10 frames are standardized-supported; the rest remain unprocessed
  until the normal resumable pipeline processes them.
- Calibration uses the official focal length and baseline, with the centered
  principal-point assumption described above.
- IRS is synthetic and includes complex reflections, transparency, darkness
  and exposure effects. The normal check is a limited geometric check; it does
  not characterize every rendering artifact or prove stereo correspondence
  quality in every region.
- No human completion validation or quality coefficient has been assigned.
