# Standardized sample contract v2

Version 2 retains the v1 canonical arrays, metadata fields and scientific
meaning, and changes the on-disk container and catalog layout. The historical
[v1 document](sample-contract-v1.md) describes the superseded ZIP layout.

## Canonical arrays

Each sample has one aligned pixel grid:

| Field | Shape | Dtype | Meaning |
|---|---|---|---|
| `rgb` | `(H, W, 3)` | `float32` | RGB values in `[0, 1]` |
| `range_m` | `(H, W)` | `float32` | Euclidean camera-center range in meters; NaN where invalid |
| `rays` | `(H, W, 3)` | `float32` | Unit ray direction for each pixel |
| `geometry_valid` | `(H, W)` | `bool` | A finite, positive range is available |
| `source_observed` | `(H, W)`, optional | `bool` | The source provides an observation at this pixel |
| `depth_filled` | `(H, W)`, optional | `bool` | The value was interpolated or filled |
| `disparity_px` | `(H, W)`, optional | `float32` | A source-provided pixel disparity target; not metric depth |

The camera convention is +X right, +Y down and +Z forward. Reconstruct
camera-space points as `range_m[..., None] * rays`. General components must
not assume pinhole projection, regular angular sampling or positive Z rays.
Samples with a non-metric target and no released camera calibration retain
`geometry_valid=false`; their `rays` are display placeholders only and cannot
be used to reconstruct points. The curation gallery visualizes aligned
`disparity_px` in its source units.
See the v1 contract's geometry and validation sections for the unchanged
coordinate and array invariants.

## Metadata and NPZ container

The `.npz` file is a deterministic ZIP archive using fast, lossless DEFLATE
compression. It contains one Unicode string scalar named `metadata`, whose
value is compact JSON, and one NPY array for each supplied spatial field. JSON
metadata carries `schema_version: 2` and the required identity, provenance,
source hierarchy, adapter version and preprocessing fields. Optional
intrinsics retain the v1 definition. Object arrays and pickle are prohibited.

The filename is the SHA-256 hex digest of the compact JSON list
`[dataset, release, source_id]`, followed by `.npz`. Read with:

```python
import json
import numpy as np

with np.load("sample.npz", allow_pickle=False) as sample:
    metadata = json.loads(sample["metadata"].item())
    rgb = sample["rgb"]
    range_m = sample["range_m"]
    rays = sample["rays"]
    geometry_valid = sample["geometry_valid"]
```

## Four-level catalog sharding

Within each configured dataset's `std` directory, each sample is stored at
exactly four directory levels below the dataset root:

```text
std/<dataset>/<00-63>/<00-63>/<00-63>/<00-63>/<sample-sha256>.npz
```

All four directory levels use numeric names from `00` through `63`. Each of
the first three directory levels has at most 64 children. The writer fills
directories in numeric order (`00`, then `01`, and so on), descending into a
child before opening the next sibling. Fourth-level directories each hold at
most 64 `.npz` files. A hidden SQLite catalog maps each sample identity to its
sequential path, so retries reuse the same slot without scanning the dataset.
If the catalog is missing, it can be rebuilt from the numeric sample tree.

This physical sharding layout is independent of `metadata.hierarchy`. Browsing
and curation continue to construct their visible tree from original source
hierarchy metadata, so sharding does not replace or flatten the raw dataset
file tree shown to users.

The writer validates arrays, checks the configured storage mount and raw-root
separation, creates shard directories without following symlinks or crossing
mounts, then atomically links a synced temporary `.npz` into its leaf. It
compares complete bytes when an identity already exists. The writer requires
an existing `std` root and confirmed mount identity.
