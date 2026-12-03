# Hypersim

## Release and acquisition

The adapter targets the public image release accompanying Roberts et al.,
ICCV 2021. The authors license the dataset under CC BY-SA 3.0. The authors
publish the image archives and split metadata. Acquire the required scene
manually from the links in their release documentation, extract it under
`evermotion_dataset/scenes` in the configured Hypersim raw root, and preserve
the original directories. This workflow uses released per-pixel geometry and
does not require the separately sold meshes. Acquisition date for the local
copy is unknown. [Official release and license](https://github.com/apple-aiml-research/ml-hypersim#the-hypersim-dataset)

The adapter reads `scene_cam_NN_final_hdf5/frame.IIII.color.hdf5`, the paired
`position`, `depth_meters` and `render_entity_id` HDF5 files in the geometry
directory, and the selected frame's pose and scale from `_detail`. It
preserves the scene and camera names as the logical hierarchy and uses the
raw-relative RGB file as its identity. The authors define train, validation
and test by scene in `metadata_images_split_scene_v1.csv`. The local metadata
lists `ai_001_001/cam_00/0` as train. Split assignments are not stored by v1 of
this adapter. [Official layout and splits](https://github.com/apple-aiml-research/ml-hypersim#dataset-organization)

## Camera, depth and color

The authors store metric Euclidean range and world positions in asset units.
Their camera axes are right, up and backward. The adapter solves for camera
coordinates using the published camera-to-world orientation and center, flips
Y and Z, and normalizes the result at every pixel. It keeps the published
range and compares it with the independently stored world-position distance
times `meters_per_asset_unit` within 0.2% plus 1 mm. The native grid is preserved
without cropping, resizing or image flips. The adapter uses the authors'
90th-percentile HDR tone mapping. [Source conventions](https://github.com/apple-aiml-research/ml-hypersim#coordinate-conventions) · [Tone mapping](https://github.com/apple-aiml-research/ml-hypersim/blob/main/code/python/tools/scene_generate_images_tonemap.py)

The adapter reads a direction from each rendered world point. If the authors'
per-scene camera parameter CSV is supplied with `--camera-parameters`, the
adapter maps half-pixel centers in normalized image coordinates through the
full `M_cam_from_uv` matrix and converts to framework axes. It checks grid size,
scene scale and unit-direction agreement with rendered positions (L2
difference at most 0.002), then uses those calibrated directions at unrendered
pixels.

When that optional table is absent, the adapter can infer the same projective
central ray map from rendered world-position directions and the released camera
pose. It fits on at most 20,000 deterministic training pixels and checks the
map on a spatially distributed 20% holdout. Every rendered direction must
agree within the same 0.002 L2 limit; otherwise the frame is rejected. The fit
matrix, training and validation counts, and measured residuals are recorded in
sample metadata. In either path, geometry validity remains false at unrendered
pixels and range is NaN. No sensor observation mask is assigned to synthetic
surfaces.
[Per-scene camera parameters](https://github.com/apple-aiml-research/ml-hypersim/tree/main/contrib/mikeroberts3000)

## Local validation

On 2026-11-30, `ai_001_001/cam_00/frame.0000` converted in memory at 1024 ×
768 with all 786,432 pixels valid. Published metric range and the scaled norm
of the world-position offset differed by at most 2.11 mm (0.076% maximum
relative difference). A separate oracle generated unit rays at half-pixel
centers from the authors' published matrix for this scene. The maximum
difference between unit vectors was 0.000438. Multiplying both by the
published range gave a maximum point difference of 1.12 mm. The scene matrix
was used only for the independent comparison. [Author calibration table](https://github.com/apple-aiml-research/ml-hypersim/blob/main/contrib/mikeroberts3000/metadata_camera_parameters.csv) · [Author ray-casting notebook](https://github.com/apple-aiml-research/ml-hypersim/blob/main/contrib/mikeroberts3000/jupyter/01_casting_rays_that_match_hypersim_images.ipynb)

The RGB, range and colored cloud were rendered and inspected in memory.
The room surfaces and windows were recognizable in the corresponding views.
Two further frame-zero checks used the authors' published calibration.
`ai_001_003/cam_00` had 751,087 valid ranges and 35,345 calibrated
directions with NaN range. The maximum rendered point discrepancy from
independent matrix rays was 3.04 mm. `ai_007_005/cam_00` used a physical
camera with nonzero lens shift. It had 786,432 valid points and a 6.89 mm
maximum discrepancy. Both archives round-tripped in memory and both
previews rendered with Agg. The configured standardized mount later became
writable in the sandbox. Frame `ai_001_001/cam_00/0` was published there and
an identical retry returned the same archive. The on-disk RGB, range, rays
and validity mask equaled the adapter's arrays. Reconstructing its points
and transforming them into world axes gave a maximum residual of 2.105 mm
from the released world positions relative to the camera center. The saved
archive was also exercised in the TkAgg preview.

A later bounded check on 2026-11-30 processed frames 0, 1 and 2 of the
same camera using the explicit frame list. Frames 1 and 2 were published to
the configured standardized directory after the previously blocked attempt.
Both archives passed ZIP integrity checks, preserved all four spatial arrays
on reopen, and reused their original files on retry. Each frame has 786,432
valid pixels. The maximum residual of reconstructed world offsets was 1.573
mm for frame 1 and 1.340 mm for frame 2, using each frame's released pose,
world positions and scene scale. Both previews rendered with Agg. The saved
frame 1 also opened through the sample browser in TkAgg and supported linked
pixel inspection and cloud rotation. These publication checks cover one
scene and camera.

On 2026-12-01, the full available `ai_001_001/cam_00` frame sequence was
audited and 97 frames were published. Every saved metadata record and array
matched a fresh source conversion exactly. Each frame has 786,432 valid
pixels. Frames 36 and 61 lack a released `depth_meters` file. Frame 39 was
excluded because its published range and scaled camera-relative world
positions differ by up to 2.065 mm (1.94% relative), exceeding the adapter's
existing tolerance. The catalog now covers one scene and camera only.

On 2026-12-01, the inferred-ray path was checked on real frames against the
authors' calibration table, independently fetched from its official GitHub
repository for this audit. For `ai_001_002/cam_00/frame.0009`, 786,431 of
786,432 pixels were rendered; inferred rays differed from the author matrix by
at most 0.00103 in unit-vector L2 distance, and the held-out fit residual was
0.00101. For `ai_001_003/cam_00/frame.0036`, 749,129 pixels were rendered;
the corresponding maxima were 0.000648 and 0.000704. Both are below the
0.002 gate. A negative case, `ai_001_005/cam_01/frame.0024`, had 0.00367
maximum disagreement with both the inferred map and the official matrix, so
the existing gate correctly continues to reject it. These checks cover three
frames and do not prove all cameras or frames meet the projective model.

## Supported-sample scope

The supported cohort currently contains 99 identities: every discovered
`ai_001_001/cam_00` frame except 36, 39 and 61, plus
`ai_001_002/cam_00/frame.0009` and `ai_001_003/cam_00/frame.0036`. Frames 36
and 61 lack the released metric depth, frame 39 fails the documented
world-position consistency gate, and the two additional frames passed the
independent ray-map comparison above. Other standardized Hypersim frames are
reported as unverified. This sample-level scope does not constitute a human
completion validation of the dataset.

## Full-release processing evidence (2026-12-03)

The current standardizer scanned all 73,403 discovered color-frame candidates.
The shared catalog reports 99 supported samples, 61,448 unverified successful
conversions, 11,756 unsupported conversions and 100 failed HDF5 reads. The
unsupported records group into 5,730 inferred ray-map disagreements, 5,159
published-range/world-position disagreements, 435 frames with rendered
positions that cannot define rays, 366 HDR/entity-ID violations, 65 invalid
camera pose or scene-scale records and one other conversion error. The 100
read failures report an HDF5 signature error. These are sample counts, not
unique scenes; multiple frames from one scene/camera can fail for different
reasons. The output inventory is fully accounted for, but the release is not
fully processed or nominated for maintainer completion validation.

A read-only comparison illustrates why range and world-position consistency
is checked per frame. In `ai_016_009/cam_02`, frame 0 had 786,432 rendered
pixels; 73.1% met the current `rtol=0.002, atol=0.001 m` range gate, and the
maximum relative discrepancy was 2.085%. Frame 49 from the same camera had
all 786,432 pixels within that gate, with a maximum relative discrepancy of
0.207%. The implementation's thresholds remain unchanged; frames that fail
the gate stay unsupported until authoritative evidence resolves which source
quantity is inconsistent.

A ray-map failure was inspected in `ai_026_009/cam_00/frame.0000`. Of
785,412 rendered pixels, the current inferred projective map had median unit
ray L2 error 0.598, 95th-percentile error 1.945 and maximum error 2.000,
compared with the 0.002 limit. Interpreting the stored pose matrix with the
opposite transpose did not improve the fit. Neither documented candidate path
for the optional per-scene camera-parameter CSV exists in this local raw copy.
This does not establish whether the frame's ray field is non-projective or its
world positions or pose are inconsistent; the frame remains unsupported.
