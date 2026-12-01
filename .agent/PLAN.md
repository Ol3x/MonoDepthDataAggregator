# Living development plan

## Standard catalog layout correction — 2026-12-01

Physical catalogs now use at most 64 numbered children (`00`–`63`) at each
of the first three directory levels and at most 64 NPZ files per fourth-level
leaf. All 5,965 current NPZ samples were relocated with same-filesystem
renames and the metadata catalog verified. Legacy ZIP count is zero. Keep
future writers, browse validation and documentation aligned with this rule.

## Verified coverage — 2026-12-01

The current iBims-1 catalog contains 100 samples. The user cleared the other
standardized outputs; Hypersim, WMGStereo and NYU std roots are now absent.
The new three-command workflow resumes these four validated adapters. A full
WMGStereo conversion (163,396 frames) and Hypersim conversion (73,403
discovered color frames) have not been started. HAMMER and DIODE remain
scientifically blocked, and RDR2 raw is absent. Do not report all-dataset
completion until these states are resolved. NYU's 10 m clamp, scene-name
mismatch, absolute accuracy, license and split mapping remain explicit
uncertainties. See QUALITY.md for evidence.

Hypersim now has 97 source-verified samples from one scene and camera. HAMMER's
local MoGe subset is documented but remains gated because its physical depth
units, depth convention and calibration lineage are not proven by the retained
files. WMGStereo has a geometrically checked adapter and covers all three
categories; its full-release pass is in progress. See the respective dataset
notes and persistent progress log.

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

Completed the iBims-1 core-wide plane check. The current scientific gate is DIODE calibration/scale; its sampled RGB and depth diagnostics are documented above.

## iBims-1 and real mixed aggregation — 2026-11-30

An iBims-1/Hypersim mixture was verified. NYU now also passes real frozen-manifest reading and project-specific crop/coverage processing. Separate annotation layers remain outside the spatial sample schema.

## Project processing recipes — 2026-11-30

Aggregation recipes cover native-grid crops and a post-crop coverage threshold. A local NYU sample passed a frozen selection, manifest read and project crop/coverage filter.

## Reading frozen mixtures — 2026-11-30

A model-independent Python iterator now loads frozen selections. Manifest-defined filters and transforms remain open.

## Reproducible selection replay — 2026-11-30

Selection replay now records project rules and the input catalog list. Project-specific filtering and preprocessing remain open.

## DIODE investigation — 2026-11-30

Resolve the DIODE calibration discrepancy with independent RGB correspondences before enabling geometry publication.

## Paged curation gallery — 2026-11-30

Gallery rendering is now bounded to three samples. Initial measurements for the real three-archive catalog and a synthetic 10,000-row hierarchy are in QUALITY.md. Measure archive enumeration on a larger real catalog before introducing an index.

Status as of 2026-12-01. The baseline repository and configured storage were inspected. See QUALITY.md for executed checks and PROGRESS.md for the resume checkpoint.

| Priority | Task | Exit evidence | Status |
|---|---|---|---|
| P0 | Repository and environment audit | Inventory modules, imports, existing scripts, tests, packaging, licenses, available data and workflows; preserve user changes | Initial audit recorded |
| P0 | Establish baseline | Reproducible test command, synthetic fixtures, baseline results and clean-install path; record failures | Clean Micromamba environment, synthetic suite and real-data conversion workflows verified |
| P0 | Specify canonical geometry and data contract | Written conventions, source-backed decisions and independent analytic tests | Versioned v1 arrays, metadata writer, central rays and archive serialization implemented and exercised on three real adapters |
| P0 | Validate NYUv2 reference behavior | Source-backed geometry, full-release correspondence, reproducible samples and explicit uncertainty | All 1,449 labeled frames standardized; full-release pixel correspondence and archive-to-source equality verified. Absolute sensor accuracy and official split mapping remain open |
| P0 | Reliable conversion and indexing | Stable source IDs, hierarchy mapping, crash/retry tests, no input mutation | Hypersim publishes and retries a real explicit frame list. Writer checks the exact archive path after sync. Indexing pending |
| P0 | First real frame | Convert, verify, publish and inspect one local frame | Complete for Hypersim `ai_001_001/cam_00/0`. Verified on disk and in TkAgg |
| P1 | First complete vertical slice | Convert fixture, visualize, select, aggregate, reproduce manifest | Real NYU sample preview, exact project selection, frozen manifest read and project crop/coverage filter verified |
| P1 | Interactive curation | Executed UI tests, independent project isolation, hierarchy and selection semantics | Tk behavior verified on Hypersim samples. NYU's 1,449-entry hierarchy is available; desktop tests skipped without a display |
| P1 | Audit remaining existing adapters | Per-dataset evidence and validation status | Pending |
| P1 | Public documentation and CI | Clean environment install, examples, documented limitations and passing checks | NYU adapter is packaged and documented; 100 tests pass, two desktop checks skipped. CI and online environment resolution remain open |
| P2 | Measure and improve scaling | Reproducible benchmarks and justified improvements | Pending |

## NYU remaining questions
- The local projection audit validates alignment and calibration correspondence, not Kinect absolute accuracy. Determine whether independent sensor characterization is available before using NYU for accuracy-sensitive comparisons.
- Preserve the observed-versus-interpolated uncertainty in `rawDepths`; the labeled `scenes` field disagrees with source filename hierarchy for 250 frames.
- Do not infer the official train/test split, legacy crop intent, or license terms until authoritative evidence is available.

## Sample resolution

Standardization, storage, curation and aggregation preserve source pixel spacing.
Do not resize sample arrays. Display-only scaling is deferred for consideration
in a later visualization milestone.

## Active iteration
The [NYU workflow](../README.md#convert-nyu-depth-v2-labeled-frames) now
publishes all 1,449 labeled frames using `rawDepths` and calibrated conversion
from depth-camera Z to RGB-camera-centered Euclidean range. All saved arrays
and provenance matched fresh source conversion. iBims-1 has 100 published core
samples and Hypersim has three. DIODE remains a diagnostic target; metric
publication needs source-backed calibration and absolute units.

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
Fresh Micromamba environments used cached conda-forge packages and NumPy wheels. Online dependency resolution remains unverified here. Storage preflight requires Linux procfs and caller-confirmed mount identity and reports a snapshot; live mount changes, quota and write failures remain writer concerns. NYU's labeled `scenes` values disagree with source filename parents for 250 frames, and no split mapping is inferred. Absolute Kinect accuracy, reuse terms and whether all sub-clamp raw values are unaltered observations remain open. Legacy formatters still reference the former `data_processing` namespace. See USER_REVIEW.md for unresolved RDR2 acquisition and storage information.
