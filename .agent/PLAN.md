# Living development plan

## DIODE field of view — 2026-12-01

Verified the local note against the authors’ devkit and compared its field of view with an independent room-corner estimate. The narrower estimate transferred to two further validation scans. Keep metric publication gated on release calibration and absolute units. A source generator, a release-linked metric reference or a known physical distance could advance these gates. Further same-center RGB comparisons alone cannot establish scale. [Evidence](../docs/datasets/diode.md#checking-the-published-fields-of-view)

## DIODE matched depth — 2026-12-01

Completed the planned depth-quantity check on three transfer pairs. The tested returns favor axial depth. Before enabling metric conversion, seek release-specific evidence for absolute units, intrinsics and crop generation. Extending the same ratio test cannot establish absolute scale. [Measurements](../docs/datasets/diode.md#testing-axial-depth-against-range-at-matched-corners)

## DIODE coupled rotation — 2026-11-30

A fixed rotation at fx=fy=1332 transferred to three other scans for one horizontal filename step at elevation field 000. Next, test range versus axial depth on independently registered, source-valid correspondences with appreciable predicted axial change. Absolute scale and release calibration still need independent evidence before publication.

## DIODE rotation fit — 2026-11-30

A pure-pitch fit transferred across two scans. Pure yaw still leaves double-digit median pixel errors. Investigate crop generation or use a rotation model that permits coupled axes before drawing conclusions about horizontal calibration. Keep depth quantity and metric scale as separate publication gates.

## DIODE independent RGB correspondences — 2026-11-30

Completed a fixed-correspondence comparison on four pitch and two yaw pairs. Neither candidate met two-pixel agreement. Before enabling a metric writer, establish release-specific crop generation or independently constrain rotation and calibration across multiple views, then test depth conventions and metric scale separately. [Measurements](../docs/datasets/diode.md#independent-rgb-correspondence-check)

## Source distribution verification — 2026-11-30

Source-package checks now include current dataset notes, diagnostics and adapter modules. Online environment resolution and automated CI remain open.

## iBims-1 plane audit — 2026-11-30

Completed the iBims-1 core-wide plane check. Outstanding geometry work includes the DIODE independent registration and NYUv2 depth frame.

## iBims-1 and real mixed aggregation — 2026-11-30

First real two-dataset mixture verified. Extend independent geometry checks to more iBims-1 samples and preserve separate annotation layers where the schema supports them.

## Project processing recipes — 2026-11-30

Aggregation recipes now cover native-grid crops and a post-crop coverage threshold. Validate a real multi-dataset mixture when another adapter passes its geometry gate.

## Reading frozen mixtures — 2026-11-30

A model-independent Python iterator now loads frozen selections. Manifest-defined filters and transforms remain open.

## Reproducible selection replay — 2026-11-30

Selection replay now records project rules and the input catalog list. Project-specific filtering and preprocessing remain open.

## DIODE investigation — 2026-11-30

Resolve the DIODE calibration discrepancy with independent RGB correspondences before enabling geometry publication.

## Paged curation gallery — 2026-11-30

Gallery rendering is now bounded to three samples. Initial measurements for the real three-archive catalog and a synthetic 10,000-row hierarchy are in QUALITY.md. Measure archive enumeration on a larger real catalog before introducing an index.

Status as of 2026-11-30. The baseline repository and configured storage were inspected. See QUALITY.md for executed checks and PROGRESS.md for the resume checkpoint.

| Priority | Task | Exit evidence | Status |
|---|---|---|---|
| P0 | Repository and environment audit | Inventory modules, imports, existing scripts, tests, packaging, licenses, available data and workflows; preserve user changes | Initial audit recorded |
| P0 | Establish baseline | Reproducible test command, synthetic fixtures, baseline results and clean-install path; record failures | Clean Micromamba install and synthetic tests verified for scalar geometry and spatial arrays. Conversion baseline pending |
| P0 | Specify canonical geometry and data contract | Written conventions, source-backed decisions and independent analytic tests | Scalar geometry and v1 spatial array validation synthetic-tested. Metadata validation, calibration correspondence and serialization pending |
| P0 | Validate NYUv2 reference behavior | Primary-source audit, synthetic HDF5 tests, real-data check if authorized and available | Projection audit and bounded real depth-field comparison complete. Labeled depth frame and pixel origin unresolved |
| P0 | Reliable conversion and indexing | Stable source IDs, hierarchy mapping, crash/retry tests, no input mutation | Hypersim publishes and retries a real explicit frame list. Writer checks the exact archive path after sync. Indexing pending |
| P0 | First real frame | Convert, verify, publish and inspect one local frame | Complete for Hypersim `ai_001_001/cam_00/0`. Verified on disk and in TkAgg |
| P1 | First complete vertical slice | Convert fixture, visualize, select, aggregate, reproduce manifest | Conversion, preview, project selection and manifest verification exercised on one local frame |
| P1 | Interactive curation | Executed UI tests, independent project isolation, hierarchy and selection semantics | Tk hierarchy, selection, preview and manifest export verified on three Hypersim frames. Larger catalogs unmeasured |
| P1 | Audit remaining existing adapters | Per-dataset evidence and validation status | Pending |
| P1 | Public documentation and CI | Clean environment install, examples, documented limitations and passing checks | Pending |
| P2 | Measure and improve scaling | Reproducible benchmarks and justified improvements | Pending |

## Initial NYUv2 investigation leads (not confirmed defects)
- Verify HDF5 axis ordering, RGB normalization, depth units, official calibration values, crop convention and meaning of rawDepths versus depths. Confirm the helper functions' ray and point definitions.
- Test off-axis Z-to-range conversion independently and verify cropped rays correspond to the same original pixels as depth, RGB and validity masks.
- Investigate whether separate output-file and processed-log writes can become inconsistent on interruption; test recovery. Check index-capacity exhaustion at the final write and ensure a committed sample cannot be reported as failed.
- Check whether failed samples are permanently skipped, whether the next-index scan tolerates partial/corrupt directories, and whether source identifiers preserve original hierarchy when relevant metadata is available.
- Check import dependencies outside the repository and whether an external projective_geometry module prevents standalone installation.

## Sample resolution

Standardization, storage, curation and aggregation preserve source pixel spacing.
Do not resize sample arrays. Display-only scaling is deferred for consideration
in a later visualization milestone.

## Active iteration
The [Hypersim workflow](../README.md#convert-and-inspect-one-hypersim-frame)
now publishes, reopens and previews one real frame on the configured volume.
The preview supports a linked pixel probe. In-memory validation also covers
one lens-shift frame and one frame with calibrated directions at unrendered
pixels. NYU output remains gated on the labeled depth convention.

The terminal browser now lists published archives by stored release,
scene and camera and opens an exact source ID in the preview. Independent project files drive terminal selection and deterministic manifests.
Manifest verification detects missing and changed archive bytes. The Tk viewer
connects project selection to the hierarchy and linked preview. The next curation milestone is to measure catalog scan and tree
population costs before choosing an indexing or pagination approach.

The current Hypersim converter accepts a bounded list of explicit frames in
one scene and camera. The configured catalog now contains frames 0–2 of
`ai_001_001/cam_00`. Frames 1 and 2 were reopened from disk, checked against
the released geometry, and reused on an identical retry. The desktop curation check used this three-frame catalog.

## Blockers / decisions
Fresh Micromamba environments used cached conda-forge packages and NumPy wheels. Online dependency resolution remains unverified here. The preflight requires Linux procfs and caller-confirmed mount identity. It reports a snapshot. Live mount changes, quota and write failures must be handled by the writer. The NYU reference script requires h5py and an external projective geometry helper. The toolbox projects points into the RGB frame while storing depth-camera scalar values, and the labeled file's exact preparation path remains open. The toolbox also uses different pixel origins in its back-projection and rectification routines. Inspect independent labeled-release evidence before connecting a metric NYU writer. Legacy writers still reference the former `data_processing` namespace and configuration names. See USER_REVIEW.md for storage and environment blockers.
