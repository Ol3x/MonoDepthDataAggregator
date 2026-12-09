# UrbanSyn

## Authoritative source information

UrbanSyn is a synthetic driving dataset of 7,539 images. RGB images are
2048×1024 PNGs. Depth is single-channel 32-bit EXR; the official dataset page
specifies `1e5` meters per stored depth unit and provides camera metadata with
focal length and sensor dimensions. See the [official dataset page](https://urbansyn.org/)
and [dataset card](https://huggingface.co/datasets/UrbanSyn/UrbanSyn).

## Adapter and geometric interpretation

The local release pairs `rgb/rgb_NNNN.png` with `depth/depth_NNNN.exr`. EXRs
contain a float32 `Y` channel and identify the pass as `Z-depth`. The adapter
uses the official `camera_metadata.json` and checks its focal length and
sensor width against each EXR's embedded Octane camera metadata. It derives
pinhole intrinsics as `fx = focalLength / sensorWidth * width` and
`fy = focalLength / sensorHeight * height`, with the image center as the
principal point. It interprets stored depth as planar camera Z, multiplies by
`1e5` to obtain meters, and converts Z to Euclidean range along the central
chief ray for each pixel.

## Independent conversion evidence and limitation

The [CUT3R UrbanSyn preprocessing script](https://github.com/CUT3R/CUT3R/blob/main/datasets_preprocess/preprocess_urbansyn.py)
reads the same EXR release, multiplies depth by `1e5`, and builds pinhole
intrinsics from the official camera JSON. The [PointDiT dataset notes](https://github.com/google-research/pointdit/blob/main/DATASETS.md)
also describe UrbanSyn as meter-scaled Z-depth with per-frame intrinsics.
These independent conversions support the projective depth convention used by
the adapter.

The embedded Octane metadata identifies a `thinLens` camera with aperture
`0.5` and f-stop `0.5`. [OTOY camera documentation](https://docs.otoy.com/houdini/CameraSettings.html)
describes f-stop as controlling depth of field, and [OTOY's camera help](https://help.otoy.com/hc/en-us/articles/25808205958811-Octane-Camera-Settings-Effects)
states that nonzero aperture enables out-of-focus regions. The canonical sample
uses the calibrated central chief-ray pinhole projection, matching the
independent preprocessing convention. It does not represent individual lens
rays; blur can mix surfaces near depth boundaries. This limitation is retained
in every sample's preprocessing metadata.

## Validation and scope

The inventory verifies all RGB/depth identities pair exactly: 7,539 pairs are
present, and the extra `Thumbs.db` in `rgb/` is ignored. Representative local
frames at the start, middle and end of the inventory were decoded and passed
the canonical array validator. Each produced 2048×1024 RGB, Euclidean range,
unit rays and validity masks; calibration matched the official camera JSON.
Their published samples were then listed by the shared curation catalog and
loaded through the same preview reader used by `curate`. The full local release
is standardized: all 7,539 source identities are standardized-supported, with
zero failed or unprocessed identities. The catalog contains 7,539 samples, and
the ZIP archives are absent from the raw root.

The flat source hierarchy is preserved as `UrbanSyn/rgb`. Semantic, panoptic
and box annotations were not included in the downloaded files and are outside
this depth sample adapter. No human completion validation or quality
coefficient has been assigned.
