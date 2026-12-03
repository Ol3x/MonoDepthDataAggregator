# Persistent development log

## 2026-12-03 — Authoritative live sample state for curation

- Replaced curation's separate project-local index and background archive
  backfill with paged read-only queries against `.sample-catalog.sqlite3`, the
  same database used by publication, wiping and source-state KPI accounting.
  The GUI watches SQLite's committed-data version and refreshes expanded rows;
  it no longer scans archives, indexes old samples or waits for a rebuild.
- Successful publication now commits hierarchy/catalog entries and source
  state with the authoritative sample catalog update. `wipe` sets a committed
  unavailable marker and clears support status before deleting files, then
  clears catalog rows. Live `curate` sessions therefore hide wiped data
  immediately. Catalog recovery preserves this marker if wiping is interrupted.
- Added regressions for publication visible to an open catalog, publication
  visible in an already-running GUI, wipe visibility and interrupted-wipe
  recovery. All 115 project tests pass (three Tk tests are skipped by the
  headless default run); the three GUI tests also pass with the desktop flag.
  `git diff --check` passes. Standardized archive contents and the fingerprinted
  conversion implementation did not change, so no wipe/regeneration was
  needed. Standardization remains stopped at the previously recorded
  126,659 WMGStereo processed checkpoint.
- Remaining review: the existing one WMGStereo catalog reservation from the
  interrupted processing run has no archive and is correctly not curatable.
  It will be retried by a future `standardize` run; no backfill is required.

## 2026-12-02 to 2026-12-03 — Current-pipeline processing

- The live `python -m curate --status` initially showed current iBims-1 and
  labeled NYU outputs (100/100 and 1,449/1,449), while Hypersim and WMGStereo
  inventories were unavailable. The configured `/dev/sda1` output volume was
  mounted read-write with 8.9 TB free; Hypersim and WMGStereo output catalogs
  had been cleared. Raw paths remain those in the local configuration.
- Started `python -m standardize` with the dedicated environment against
  current raw data. iBims-1 and NYU completed without failures. The Hypersim
  scan completed all 73,403 sources. The final catalog
  reports 61,547 processed (99 supported, 61,448 unverified), 11,756
  unsupported and 100 failed. The conversion loop logged 11,856 errors; its
  message summary grouped many distinct errors as “other.” A read-only catalog
  aggregation gave exact per-source counts: 5,730 inferred ray-map
  disagreements, 5,159 published-range/world-position disagreements, 435
  frames with positions that cannot define rays, 366 HDR/entity-ID violations,
  65 invalid camera pose/scene-scale records, one other unsupported conversion,
  and 100 HDF5 signature failures. The 11,756 unsupported plus 100 failed
  records account for all errors. A raw-data comparison in
  `ai_016_009/cam_02` also showed a frame-level range discrepancy: frame 0 had
  maximum relative error 2.085% (73.1% of rendered pixels passed the current
  tolerance), while frame 49 had all pixels pass (maximum 0.207%). No
  thresholds were changed. See the Hypersim dataset page for details.
  A representative ray-map rejection in `ai_026_009/cam_00/frame.0000` had
  median inferred projective-ray L2 error 0.598, p95 1.945 and maximum 2.000.
  Transposing the stored pose matrix did not improve the fit; the local copy
  lacks both expected camera-parameter CSV paths. Whether the source is
  non-projective or its world positions/pose are inconsistent remains unknown.
  Unsupported details and unresolved causes must be reviewed before any change
  to the scientific thresholds. The run has advanced to WMGStereo, whose
  inventory has 163,396 candidates. Its 5 TB reserve check passed with 7.6 TB
  free; at the latest status read, WMGStereo had processed 126,659/163,396
  candidates with 178 samples in the 300-member supported cohort. The volume
  reports 4.6 TB free as outputs accumulate. The overall status reports
  1,826 supported samples (1,449 NYU, 100 iBims-1, 99 Hypersim and 178
  WMGStereo), zero human-validated datasets and two awaiting human validation.
- Human completion-validation nominations, with no official decisions or
  coefficients entered:
  - iBims-1 core raw: 100/100 processed and supported; 0 remaining, failed,
    unsupported or unverified. The full core list has independent plane checks
    across 8,540,098 labeled pixel-plane comparisons. Known scope limits and
    unverified reuse terms are documented in `docs/datasets/ibims-1.md`.
  - NYU Depth V2 labeled: 1,449/1,449 processed and supported; 0 remaining,
    failed, unsupported or unverified. The full projected grid has independent
    correspondence checks across 304,610,651 projected pixels. Metric sensor
    accuracy, acquisition terms, and the official split mapping remain open;
    see `docs/datasets/nyu-depth-v2.md`.
  These are nominations for human review only. The authoritative validation
  table and official weighted KPI remain unchanged.
- Corrected `docs/datasets/wmg-stereo.md`, which had described the 300-frame
  scientific support cohort as if it were the standardizer's output limit.
  The page now distinguishes full-release conversion from the audited cohort.
  Early unsupported errors mostly concern disagreement between published
  range and world positions; some inferred projective ray-map residuals exceed
  the documented 0.002 bound. Do not relax scientific thresholds without new
  evidence.
- At the subsequent live read (12,515 processed, 1,153 unsupported), grouped
  unsupported causes were 612 range/world-position disagreements, 449 ray-map
  residuals over 0.002, 87 HDR/entity-value violations and 5 camera pose or
  scale errors. These are moving counts, not final release totals.
- At 47,000 scanned, the KPI showed 100 retryable Hypersim read failures, all
  with an HDF5 signature error. A read-only check found 73 zero-byte files,
  one nonzero all-zero file (`ai_038_010/cam_00/frame.0026`), 26 files that
  open successfully now, and no other nonzero unreadable files. Re-run
  standardization after this pass to retry the 27 nonzero files; the 74
  malformed raw files remain untouched and must stay unsupported/failed.
- The WMGStereo run was interrupted at the user's request after 126,600
  progress messages; the final catalog snapshot is 126,659 processed and
  36,737 remaining, with zero failed or unsupported and 178 supported. Resume
  using `python -m standardize`; it skips completed samples. Hypersim's
  grouped errors are available in the process output, and WMGStereo is now
  being processed. The historical notes below describe
  older processing states and must not be used as current counts.
- After the WMGStereo pass, reconcile its final sample states and independently
  validate representative saved/raw samples beyond the 300-frame cohort. Decide
  from per-sample calibration checks and cross-view evidence whether support
  can be generalized. Preserve the current support scope until that evidence
  is reviewed; any implementation change will require current-pipeline
  regeneration under the authorized obsolete-output lifecycle.

## 2026-12-02 — Incremental KPI and output lifecycle alignment

- Replaced archive/raw-tree status reconciliation with counters derived from
  per-source state in each standardized sample catalog. Standardization records
  support-cohort membership, unverified outputs, unsupported conversions and
  retryable failures; the status command reads this state and the current
  processing fingerprint without opening NPZ files.
- `wipe` now clears both configured standardized and visualization outputs,
  resets sample state while retaining known source inventory counts, and keeps
  curation projects untouched. It reports datasets whose configured output
  volume is unavailable. The configured RDR2 path remains on the root volume
  and is skipped.
- `standardize` invalidates outputs whose stored implementation fingerprint
  differs from the current adapter, shared geometry and writer code, then
  rebuilds them through the current pipeline. Source inventory fingerprints
  detect removed or added identities, and changed inventories trigger the same
  reset. A changed implementation or inventory makes any prior human validation
  record ineligible until renewed by a human.
- Removed the unused legacy `format/`, `visualize/`, `mdda.py` and tar helper
  code. The current public commands are the three documented in `AGENTS.md`.
- The pre-wipe readout below is historical only. Standardized outputs were
  cleared before this implementation change. A fresh current-pipeline pass has
  now regenerated iBims-1 (100/100) and labeled NYU (1,449/1,449), both with no
  failures. `python -m curate --status` reports 1,549 processed and supported,
  zero failed, unsupported, remaining or unverified, and two datasets awaiting
  human validation. Five configured datasets have no
  current inventory state yet; Hypersim and WMGStereo remain to be regenerated,
  and RDR2 storage is still unavailable. No human validation decisions exist.

## 2026-12-02 — Resumed configured standardization

- Confirmed the configured output volume is the read-write `/dev/sda1`
  mount (`/datasets/std_mdda`), with about 6.0 TB free at the start. Used the
  dedicated environment's Python executable directly because Micromamba could
  not open its default process lock under the sandbox.
- Ran `python -m standardize` against the configured raw trees. iBims-1 and
  labeled NYU reconciled as 100/100 and 1,449/1,449 with no failures.
- Hypersim scanned all 73,403 discovered color-frame candidates. The current
  catalog contains 61,547 readable archive paths; 11,856 candidates failed
  conversion, so this release remains incomplete. At least 5,159 failures
  reported disagreement between published range and world positions, camera
  center or scene scale. Additional grouped errors included inferred-ray-map
  residuals over the 0.002 threshold; the complete diagnostic output exceeded
  the tool output limit, so other failure causes remain unreported here.
- WMGStereo was interrupted at the user's request. The last process report was
  127,700/163,396 scanned with zero conversion failures and 35,696 not yet
  scanned. It exited with status 130. The post-stop catalog has 127,746 rows,
  127,745 regular archives and one reserved path with no archive:
  `00/00/31/12/deddb079e04bce2c8d48cc6923837c4dc136087c537188272fa9da39a0d3e347.npz`.
  The catalog completion flag is `0`. The allocator reuses the same identity
  and ordinal, and the writer publishes atomically, so rerunning
  `python -m standardize` safely retries it and skips completed files. Raw
  data was not modified. Processing remains stopped for the user's discussion.
- No adapter, configuration or raw data changed. Supported-sample evidence
  and fully processed dataset counts are unchanged by generating more outputs.
- Increased only Hypersim's progress print interval from 100
  to 1,000 frames. A captured run's verbose progress crowded its grouped
  failure summary out of the tool output; the current live process had already
  imported the prior code, so this affects future invocations only.

## 2026-12-01 — WMGStereo full-release partial processing and throughput audit

- Resumed the supported WMGStereo adapter against the configured raw release after confirming the raw and `std` paths share the mounted `/dev/sda1` volume, which reports as rotational and read-write. Storage preflight passed with about 10.9 TB free and a 5 TB reserve.
- Processed 7,666 of 163,396 WMGStereo frames (all currently from `Flying`), with zero conversion failures. The catalog has 7,666 regular archives and no missing files after recovering the one archive reservation left by clean interruption. They occupy 204,940,256,780 bytes; 155,730 source frames remain. The output volume had about 9.8 TB free after this pass. `python -m standardize` resumes these archives by identity.
- Reopened three archives from the newly processed range (ordinals 0, 3,832 and 7,664), validated their canonical arrays, freshly converted their raw sources, and matched RGB, metric range, rays and validity masks exactly. The archive recovered after interruption was also reopened and its arrays validated. Earlier source reprojection evidence for 300 WMGStereo frames across Flying, Indoor and Nature remains the basis for scientific generalization; the new saved subset so far covers Flying only.
- Re-measured throughput: approximately 3 samples/s, with 26.7 MB per uncompressed archive. Raw reads and output writes use the same rotational disk, and sampled block counters showed write-dominated I/O. A representative conversion took 0.105 s; serialization to temporary storage took 0.014 s. Lossless DEFLATE level 1 produced 12.8 MB in 0.247 s on a representative archive, versus 0.478 s for level 6. This suggests a possible modest gain from a format-policy change, but no format or code changes were made; the current contract specifies uncompressed NPZ. A 2x speedup is not established.
- The general `standardize` pass was interrupted at 6,500 Hypersim candidates to prioritize this bounded WMGStereo continuation. The Hypersim catalog currently has 6,117 readable archives from 73,403 candidates and one pre-existing catalog row without a file; that stale row is not counted as a processed sample. Its earlier interrupted pass reported 442 failures in the first 6,500 candidates. See the current KPI snapshot and resume with `python -m standardize`.

## 2026-12-01 — Large-catalog curation startup

- Replaced GUI startup's recursive archive scan and all-sample Treeview build with a paged SQLite hierarchy browser. Sample and scene previews now request bounded sample pages.
- Newly published samples update their hierarchy index during the already-verified standardization write. Older identity catalogs are indexed in resumable background batches into ignored local project state; their source catalogs remain read-only during curation.
- Supported-sample and completed-dataset counts did not change. On the configured 7,638-row catalog, cold project-cache startup reached the first Tk update in 406 ms and background indexing completed in 7.4 s; one stale Hypersim identity row points to a missing archive. A temporary 20-million-row SQLite fixture reached first Tk update in 213 ms, with 0.16–0.20 ms release, hierarchy and sample page queries. These synthetic rows establish query scaling only, not real-sample support.
- All 114 tests passed in the Mamba environment with the desktop display enabled, including the updated lazy-tree and paging tests. The test suite also passed package construction with the new module included.

## Historical pre-wipe KPI snapshot — 2026-12-02

Run `python -m curate --status` in the dedicated environment for the current
processed, supported, failed, unsupported, remaining and unverified counts.
The command reads status rows from each configured `std/.sample-catalog.sqlite3`;
standardization updates those rows when it processes a source identity, and
`wipe` resets sample rows while retaining the source inventory count. It does
not inspect standardized archives or raw trees. A code fingerprint identifies
whether stored outputs match the current standardization implementation; a
mismatch is reported obsolete and `standardize` wipes and regenerates that
dataset. Human completion decisions and official coefficients come only from
`.agent/DATASET_VALIDATION.md` and are counted only when their implementation
fingerprint matches the current one.

At this checkpoint, the live report found 190,842 catalog rows, 190,841
regular archives and one WMGStereo catalog reservation without a file. It
validated the documented support cohorts against current archive identity and
all canonical arrays: 1,449 NYU labeled, 100 iBims-1 core, 179 WMGStereo and
99 Hypersim, for 1,827 supported samples. The deterministic WMGStereo cohort
contains 300 samples, but only 179 are currently published (100 Flying, 79
Indoor, zero Nature); the missing 121 are not counted as supported. The
remaining 189,014 regular archives are unverified beyond catalog membership
and path availability; three configured datasets have no measurable source
inventory in this report.

Source coverage was 61,547/73,403 Hypersim, 127,745/163,396 WMGStereo,
100/100 iBims-1 core and 1,449/1,449 NYU labeled. The report found one failed
archive reservation and 47,507 remaining source samples across Hypersim and
WMGStereo. This checkpoint reflects the live report, not a completion claim.

No human dataset validation records were present, so the official
quality-weighted KPI remains 0.000 and fully processed releases await human
validation. See `curate --status` for fresh values; see QUALITY.md and the
dataset notes for the scientific limitations and audit evidence.

## Fresh standardization replay — 2026-12-01

Reordered the supported-dataset pass in `standardize.py` so the complete
iBims-1 core and labeled NYU release are reached before the long Hypersim and
WMGStereo catalogs. Re-ran `python -m standardize` against configured raw
data. iBims-1 reported 100/100 already present; NYU was freshly published as
1,449/1,449 and all 1,449 archives were independently reopened and compared
array-for-array and provenance-for-provenance with fresh raw conversions.
Hypersim replay is partial and resumable. Before adding the inferred-ray
fallback, the first run traversed 2,500 candidates and left 1,951 samples.
After the fallback was validated on real frames, the standardizer resumed;
the latest inventory was 6,088 samples while it had traversed 6,500 candidates
in the new pass. The optional camera-parameter CSV remains absent from the
configured raw tree. The configured volume remained mounted read-write with
about 10 TB free at the last check. WMGStereo has not yet been reached. If
interrupted, rerun `python -m standardize`; existing identical samples are
skipped and previously rejected Hypersim frames are retried.

The user requested that work stop after the current polling action. The active
standardization process was interrupted cleanly with Ctrl-C at 6,500/73,403
Hypersim candidates; the atomic writer leaves completed archives reusable and
the same command resumes from the catalog.

The per-frame Hypersim failure printout obscured progress, so batch failures
are now tallied by error and reported at dataset completion with up to three
example source IDs per error class (also applied to other supported adapters).
The first resumed pass reached 2,500 of 73,403 candidates before the ray-map
improvement was developed; it has since been superseded by the resumable pass
described above. Publication remains atomic and identity-addressed.

Added periodic `successful`, `failed`, and `remaining` counts to later
standardizer runs so interrupted work has a useful partial-status report; the
two focused progress/failure-summary tests pass. A packaging check found the
development README missing from source distributions; `MANIFEST.in` now
includes `docs/development/*.md`, and the packaging regression passes.

## Three-command workflow and sequential catalog — 2026-12-01

The user explicitly requested `python -m standardize`, `python -m wipe` and
`python -m curate` as the project's main interaction. Added these entry
points. Standardization currently resumes supported adapters (Hypersim,
WMGStereo, NYU and iBims-1) through an identity SQLite catalog and leaves
scientifically blocked or missing configured datasets clearly incomplete.
Wipe clears only configured `std` trees after mount and raw-separation checks;
curate launches the existing GUI. All 108 tests pass (2 display skips).

The user deleted standardized outputs before requesting a fresh iBims-1 run.
The current iBims catalog was republished and then packed in sequential
numeric order: 64 files in `00/00/00/00`, 36 in `00/00/00/01`, with no other
shard directories. Catalog validation reads 100 samples with zero errors.
Current std roots for Hypersim, WMGStereo and NYU are absent; their raw roots
remain available. RDR2 raw is absent. HAMMER and DIODE raw remain configured,
but no adapter is enabled pending scientific validation. Hypersim discovery
finds 73,403 candidate color frames; WMGStereo has 163,396. No full release
conversion was started during this command implementation.

## Standard catalog layout correction — 2026-12-01

Corrected the interpretation of the requested sharding width: each of the
first three directory levels now has at most 64 children, named `00` through
`63`; the fourth numeric level is also named `00` through `63`, and each leaf
holds at most 64 NPZ samples. Replaced the previous
hex-nibble routing in the allocator, browser validation, tests and v2 contract.
Moved all existing catalogs on the configured `/dev/sda1` filesystem with
same-filesystem renames, preserving the NPZ bytes: 97 Hypersim, 4,319
WMGStereo, 1,449 NYU and 100 iBims-1 (5,965 total). Catalog scan verified
four-level depth, identity routing, readable NPZ metadata and leaf counts at
most two. Maximum observed child counts by level were [64,52,7] for WMGStereo,
[64,25,4] for NYU, [51,5,2] for Hypersim and [48,4,2] for iBims-1. These
shard names are numeric decimal strings only. New publication fills the
four-level tree sequentially in numeric order and uses a hidden SQLite identity
catalog for idempotent retries. The current iBims-1 files were repacked into
that order (first sample under `00/00/00/00`, final under `00/00/00/01`). No
ZIP files remain. Focused suite: 30 passed, 2 display tests skipped.

## WMGStereo integration — 2026-12-01

Added a source-calibrated WMGStereo adapter and dataset guide. An independent
camera-to-camera reprojection audit covered 240,000 sampled pixels. Published
100 frames from each of Flying, Indoor and Nature after confirming the
configured `/dev/sda1` mount and free space. All 300 deterministic conversions
passed, all archive identities are present in the browser catalog, and the
saved validity grids contain 266,678,308 valid pixels. Repeating publication
verified byte-identical archives. The 300 archives occupy 8,018,708,995 bytes.
The raw release contains 163,396 frames; full conversion remains available as
incremental work. Four focused adapter regressions passed. The two measured
Indoor baselines below the paper's stated nominal range and tiny Nature
off-axis pose residuals are documented; values were preserved because the
released disparities reproject consistently. No raw files changed.

## WMGStereo full-release pass — active

This checkpoint is superseded by the catalog-layout correction below: the old
ZIP migration was stopped and its legacy files were deleted at the user's
direction. The present WMGStereo NPZ catalog has 4,319 samples; full 163,396
frame conversion has not been completed.

The former full-release migration checkpoint and its ZIP count are obsolete.
See the catalog-layout correction above for current on-disk counts.

## HAMMER source and local-format audit — 2026-12-01

Read the authors' paper, supplement, dataset page and repository and inspected
the local MoGe-formatted subset. The indexed 775 entries cover seven training
scenes and share one normalized intrinsics matrix; all PNGs use `unit=1`, but
MoGe defines that field only as a multiplier, so the physical unit is not
identified by the file alone. The older formatter's axial-Z interpretation
is not independent source evidence. Added a dataset note and kept publication
gated pending traceable source calibration/depth semantics. No raw or
standardized HAMMER files changed.

## Hypersim sequence expansion — 2026-12-01

Expanded the published `ai_001_001/cam_00` sequence from 3 to 97 frames.
Every archive was reopened and its metadata plus RGB, range, rays and validity
array matched a fresh conversion exactly. The 97 frames contribute 76,283,904
valid pixels. Frames 36 and 61 have no released `depth_meters` file; frame 39
fails the source-position/range consistency check (2.07 mm absolute, 1.94%
maximum relative discrepancy). The Hypersim catalog now has 97 samples and the
three active catalogs total 1,646 samples. Raw files were unchanged. The
configured `/dev/sda1` output mount was checked before publication.

## NYU Depth V2 labeled integration — 2026-12-01

Added `ds_utils.nyu`, documented its calibrated conversion, and published
all 1,449 labeled frames as canonical samples. The full catalog contains
304,610,651 valid observed depth pixels; every archive's arrays and metadata
were read back and matched exactly to a fresh conversion. Real projection
correspondence was audited over all valid raw pixels, a sample was rendered,
and a frozen manifest/crop replay succeeded. All 100 tests pass with two
interactive skips. The current catalog totals are 1,449 NYU + 100 iBims-1 +
97 Hypersim samples; the remaining configured catalogs are empty. Evidence,
coverage and unresolved scene-label, sensor-accuracy, license and split
questions are in QUALITY.md and docs/datasets/nyu-depth-v2.md. No raw files
were modified. The controller owns checkpointing.

## iBims-1 archive-to-source audit — 2026-12-01

Reopened all 100 published core archives and compared each one with a fresh
read-only conversion from raw data. Canonical arrays and provenance metadata
matched exactly for every sample. Evidence and limits are in QUALITY.md. No
dataset files changed and no automated test suite was run. Current verified
real-data coverage includes 100 usable iBims-1 samples and the previously
validated Hypersim frames; DIODE remains diagnostic work, with RDR2 absent at
its configured raw path and structured3D/irs unconfigured.

## iBims-1 core dataset publication — 2026-12-01

Resumed with the DIODE diagnostic as the recent focus and the documented
real-data priority still open. Added resumable batch processing for the
explicit iBims-1 core list. Confirmed the configured output's mount identity,
writability and free space before writing. Converted and atomically published
all 100 real core images; 100 ZIP archives totaling 851 MiB are now in the
configured iBims-1 `std` directory. The standard catalog reader found 100
entries and zero metadata errors. Reopened and rendered `corridor_01` through
the standard preview path with 306,965 valid cloud points. Existing all-core
plane-audit evidence is recorded in QUALITY.md and docs/datasets/ibims-1.md.
No tests were run. To resume, inspect `git diff`, replay `--all --check-only`,
and if desired repeat publication with the confirmed mount arguments in the
iBims-1 guide; identical archives are reused and differing content conflicts.
Unresolved: absolute sensor accuracy and source observed/interpolated status.

## DIODE field of view — 2026-12-01

Started from clean HEAD `793c460` with no interrupted implementation. Verified the calibration note's SHA-256 against the pinned public devkit. Added and tested a read-only FOV input to the RGB diagnostic. Two new transfer scans favored the independently reported narrower angles. Six configured raw roots were readable. RDR2's raw directory remained absent, and structured3D and irs remain unconfigured. For recovery inspect `git diff HEAD` and rerun the documented comparisons and suite. No dataset writes or conversion state to recover.

## DIODE matched depth recovery — 2026-12-01

HEAD `1095d58` had a staged, interrupted `--compare-depth` implementation, with no other pending changes. Preserved that index entry. Completed the diagnostic with regression coverage, real measurements and documentation. Six configured raw roots were readable. RDR2's raw directory remained absent, with the intended device unresolved. structured3D and irs remain unconfigured. No dataset writes. For recovery inspect `git diff HEAD` to see the staged implementation and the working-tree additions together, then replay the commands in USER_REVIEW.md and QUALITY.md.

## DIODE coupled rotation — 2026-11-30

Resumed from clean HEAD `a115d31` with no interrupted edits or new user answers. Added and checked a read-only three-axis rotation fit with frozen transfer on real indoor and outdoor RGB pairs. Across the three transfer scans, 107/109, 76/77 and 31/37 matches landed within two pixels at the square-pixel hypothesis derived from pitch. [Measurements and reproduction](../docs/datasets/diode.md#transferring-a-coupled-rotation-across-scans). Six configured raw directories were readable. RDR2's configured raw directory remained absent, with mount identity unresolved. structured3D and irs remain unconfigured. No dataset files were written. To resume an interrupted worktree, inspect the unstaged diff and rerun the suite in QUALITY.md. No conversion state needs recovery.

## DIODE rotation fit — 2026-11-30

Resumed from a clean tree at `8972634`. Extended the read-only overlap diagnostic to fit single-axis rotation and the active focal length from RGB. Verified pitch and yaw on one training pair per axis, then replayed each on a separate validation scan. [Method, measurements and reproduction](../docs/datasets/diode.md#fitting-single-axis-rotations-from-rgb). No conversion or dataset writes. Six configured raw roots were readable. RDR2's configured raw directory was absent, and the earlier device question remains open.

## DIODE independent RGB correspondences — 2026-11-30

Resumed from a clean working tree at `72a72b0`. Added a read-only RGB matching mode to the existing overlap diagnostic and exercised it on indoor and outdoor crops. The previous overlap scores still reproduce. The smaller reprojection errors for the 1.4× focal lengths leave residuals on both axes. Preserve the publication gate and the existing request for the calibration note's provenance. Raw and standardized storage were read-only during this work. Six configured raw roots were readable. RDR2's configured raw root was absent and its intended device remains unconfirmed.

## Source distribution verification — 2026-11-30

Included the documented DIODE diagnostic in source distributions. The packaging regression now checks all dataset notes, public modules and test files, including the Polyscope viewer.

## iBims-1 plane audit — 2026-11-30

Added a read-only iBims-1 plane audit with JSON records and explicit annotation issue reporting. All 100 core images loaded and 244 released plane equations were evaluated.

## iBims-1 and real mixed aggregation — 2026-11-30

Published corridor_01 from iBims-1 core raw using one-based source calibration, matching both evaluation masks and scaling Z against released metric plane parameters. Replayed a four-frame iBims-1/Hypersim mixture.

## Project processing recipes — 2026-11-30

Added a versioned processing recipe, decision audit CLI and iterator over included samples. It embeds the frozen selection and records the native-grid crop and minimum valid geometry fraction.

## Reading frozen mixtures — 2026-11-30

The manifest iterator verifies archive bytes and validates arrays before yielding a sample with its provenance. It loads one archive per iteration and supports legacy and current manifests.

## Reproducible selection replay — 2026-11-30

Manifest v2 embeds the selection policy and can replay it after a project file changes. Browser startup and export read rules and the default from one project snapshot.

## DIODE investigation — 2026-11-30

Added a read-only DIODE overlap diagnostic and documented the real depth/mask evidence and calibration ambiguity.

## Paged curation gallery — 2026-11-30

Group previews now load three frames per page. Dataset-level previews span releases. Paging and hierarchy navigation cancel queued reads and discard stale results. The full tree remains available for selection and counts.

## Larger hierarchy controls and project inclusion default — 2026-11-30

Replaced the GUI's Include and Exclude columns with one effective Include
checkbox per hierarchy row. Clicking writes the opposite of the effective
state; right-click clears the explicit rule. Added a persisted project policy
for uncurated samples, and wired it through listing and manifest generation.
Raised hierarchy row height and text size for larger, easier-to-hit controls.
Version 1 project files retain their exclude-by-default behavior.

## Separate 2D sample inspection from 3D launch — 2026-11-30

Selecting a sample now displays only its 2D row. A dedicated Open 3D view button launches Polyscope. Clicking a sample in the scene gallery selects it without launching 3D.

## Responsive scene navigation — 2026-11-30

Scene and camera selections now create preview placeholders immediately, then load RGB and depth previews on two background workers and draw completed samples progressively. Selecting a sample launches Polyscope directly without redundantly reading all arrays in the curation process. Gallery updates are discarded when the user changes selection, and workers are cancelled on window close.

## Polyscope desktop renderer — 2026-11-30

Replaced the Plotly browser viewer with a separate Polyscope process for
samples. The Tk window now remains responsive while Polyscope manages its
OpenGL context.

## Scene previews and WebGL sample view — 2026-11-30

The curation window now displays all descendant samples as paired RGB and
range previews when a hierarchy row is selected. Selecting a sample opens a
browser WebGL point cloud using Plotly Scatter3d. Plotly 7.2.0 was installed
in the project environment.

## Full-resolution point clouds — 2026-11-30

Removed point-cloud subsampling in both previews in response to user
feedback. The desktop Hypersim run loaded all 786,432 points for frame 1 and
exercised rotation and pixel probing.

## Camera-facing point cloud — 2026-11-30

Both preview layouts now open the cloud looking along camera +Z, with +X
right and +Y down. Rotation and linked pixel probing were verified on a
published Hypersim frame.

## Scalable desktop font installed — 2026-11-30

- Installed Tk with Xft after access to the named environment was granted.
  The viewer now sizes its fonts using measured line height. Verified on
  the existing display and reran the desktop suite.

## Desktop text sizing — 2026-11-30

- Addressed the user's report of tiny curation text. The viewer requests a
  minimum 13-point Tk font, sizes rows and the count column from font metrics,
  and uses larger probe and cloud labels.
- The installed Linux Tk build exposes only the fixed 10-point X11 font.
  The solver resolved a one-package replacement with the Xft build. The
  existing environment is outside the writable paths, so the README and
  USER_REVIEW.md record the installation command. See QUALITY.md for validation.

## Graphical curation recovered — 2026-11-30

- Reviewed the existing `4f3c72a` checkpoint and resumed its Tk verification. No new user feedback was recorded. Read-only discovery found six configured raw roots, and RDR2 remains absent at its configured location.
- Exercised selection, linked previews and verified manifest export on three published Hypersim frames. Adjusted the embedded cloud zoom after small-window screenshot review. Added desktop usage instructions. Normal and optimized suites both passed 73 tests with desktop checks enabled.
- Next, measure catalog scan and tree population costs before choosing whether to add indexing or pagination. Keep the real conversion workflow bounded and retain the existing NYU geometry gate.

## Flat archive publication recovery — 2026-11-30

- Resumed the interrupted `9ee8300` checkpoint with frame 0 as the only
  published archive. No new user answers or reported defects were recorded.
  The starting writer tests passed. Review reproduced an incorrect success
  when the archive filename was replaced after sync. The writer now holds
  the linked or matched inode open through the final filename check.
- Published frames 1 and 2 on the configured Hypersim volume after checking
  its mount identity, writability and space. The live retry reported the
  same paths and preserved all three archives. The browser listed all three
  frames, and the saved frame 1 passed TkAgg probe and rotation checks.
  Normal and optimized Micromamba test runs each passed 70 tests. See QUALITY.md.
- If interrupted, inspect the unstaged diff and rerun
  `XDG_CACHE_HOME=/tmp/monodepth-process-cache micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v`.
  To resume publication, confirm the same configured mount and rerun the
  explicit list `1 2` using the README commands. The writer can reuse any
  identical archive already linked. Preserve older archives and investigate
  any conflict before proceeding. A partially written anonymous file is
  reclaimed when the process exits.
- Next, connect graphical preview and project selection on the three-frame
  catalog. The controller owns the Git checkpoint.

## Explicit Hypersim frame lists — 2026-11-30

- Started from clean HEAD `88e3b66`. No new feedback or defects were recorded.
  The desktop display was inaccessible in the sandbox. Chose a bounded
  real-data improvement on the existing adapter.
- The converter processes one camera's explicit frame list in order and stops
  at the first failure. The ordinary single-frame and preview commands remain
  available. Publication is atomic per frame, and retry reuses identical
  archives. See QUALITY.md for the positive and negative tests.
- Frames 0–2 of `ai_001_001/cam_00` passed the real read-only check.
  Nested sandbox mounts in the configured Hypersim std directory blocked
  publication. The existing archive inventory and inspected raw file
  fingerprints stayed the same. Six configured raw roots were readable, and
  RDR2 remained absent at its configured location. See USER_REVIEW.md.
- If interrupted before the controller checkpoint, inspect the unstaged
  diff and rerun `XDG_CACHE_HOME=/tmp/monodepth-process-cache micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v`.
  For a future publication interrupted after writing a frame, retry the same
  explicit list after fixing the failure. Keep an existing archive if the
  writer reports a content conflict.
- Resume with graphical curation when an interactive display is available.
  Obtain a larger published sample set before measuring browsing scale.

## Deterministic selection manifest — 2026-11-30

- Added a read-only export and verification command. Two project files over
  the same published Hypersim catalog produced one-sample and empty manifests.
  The included archive checksum matched an independent full-file read, and
  verification worked after removing the temporary project file.
- Next, connect graphical preview and hierarchy selection. Establish
  multi-frame browsing and manifest costs before introducing an index.

## Project-scoped terminal curation — 2026-11-30

- Added persistent dataset, hierarchy and exact sample rules to the terminal
  browser. An actual Hypersim archive was selected and excluded across two
  independent project files. No dataset writes were needed.
- The persistent Micromamba environment was still available. Six raw roots
  were readable. RDR2 remained absent and structured3D and irs unconfigured.
- Next, build a reproducible manifest from a selected set and verify that
  missing or changed archives are detected on reuse.

## Published sample browsing — 2026-11-30

- Added terminal listing by release and hierarchy prefix, plus preview by
  source ID. Verified both against the existing published Hypersim frame.
- Six configured raw roots were readable. RDR2 was absent. Used the
  existing named Micromamba environment. The browser only read data.
- Git staging failed because the Git directory is read-only. The next
  milestone is project-scoped selection and persistence.

## Published Hypersim sample and linked pixel probe — 2026-11-30

- Confirmed the configured Hypersim std bind mount was writable. Published
  `ai_001_001/cam_00/0`, retried idempotently and reopened the resulting ZIP.
  Six configured raw roots were readable. RDR2 remains absent, and the two
  unconfigured datasets still need local entries if acquired.
- Added a linked RGB, range and cloud pixel probe. Verified it on the saved
  frame in a TkAgg window and exercised signed rays and missing range with
  a synthetic regression test. See QUALITY.md for geometry and GUI evidence.
- The read-only Git mount blocks the local checkpoint. Resume with logical
  hierarchy browsing over published archives.

## Standalone Hypersim archive preview — 2026-11-30

- Added a command to reopen a standardized archive independently of conversion.
  Six configured raw roots were present. The RDR2 raw path remained absent.
- Verified the reader and rendering with a real Hypersim frame in memory.
  The configured Hypersim volume remains read-only, so publication is still
  pending. The read-only Git mount prevents a local checkpoint.

## 2026-11-30 — Hypersim calibration and persistent environment

- Created the persistent named environment from `environment.yml` after
  the approved retry resolved channel access. Existing environments were
  preserved. Sandboxed Micromamba runs use a writable process cache in /tmp.
- Added opt-in author calibration and exercised two additional local
  frames, including one with unrendered pixels and one with lens shift.
  See QUALITY.md for numeric checks. Publication remains blocked on the
  configured read-only volume. RDR2 is still absent.

## 2026-11-30 — First real Hypersim frame

- Started from clean `8794b97` on `autonomous-development`. Prioritized the
  user's real-data milestone. Six raw roots were readable. RDR2 remained
  absent at its configured path.
- Converted `ai_001_001/cam_00/0` in memory, round-tripped the sample archive,
  and inspected and rotated its real RGB-colored cloud. The independent
  camera matrix check measured 1.12 mm maximum point discrepancy at the
  published range. See QUALITY.md and the Hypersim dataset page.
- Reviewed the risk of accepting a finite placeholder position at an
  unrendered pixel. Added explicit rejection until authoritative ray
  calibration is integrated. The 55-test suite passed.
- The actual publication command was blocked by the read-only configured
  std mount. Resume with the README command from a writable context.
  The Git mount is read-only. Changes are ready for the controller checkpoint.

## Resume checkpoint
- Removed the unused pinhole resize API and its five dedicated tests. The implementation remains in Git history. Reviewed the pending signed-ray validator and optional-intrinsics writer changes. The next gate is a bounded, read-only audit of Hypersim traceability and ray construction before any integration. The Git mount is read-only.
- 2026-11-30 central-camera contract iteration started from clean HEAD `e9072fc` with 54 passing tests. If interrupted, inspect the unstaged edits and rerun `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` before resuming. The new round trips use temporary synthetic fixtures with automatic cleanup.
- 2026-11-30 writer iteration began from clean HEAD `2f28987`. If interrupted before the new evidence entry, inspect `git status --short` and the unstaged writer and storage changes, then rerun `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -p test_writer.py -v` before proceeding. Writer verification uses temporary fixtures only. An unlinked temporary archive is reclaimed when the writer exits. A visible archive from an interrupted publication can be checked by repeating the same write.
- Branch `autonomous-development`, starting HEAD `3b4fe0b`. The worktree was clean at the start. There were no new answers or defects in USER_REVIEW.md. The controller owns the Git checkpoint.
- Resume at the [storage preflight](../README.md#check-an-output-volume-on-linux) and its [evidence](QUALITY.md#2026-11-30-output-storage-preflight-evidence). Next exercise a bounded synthetic writer with confined child writes and recovery tests. If interrupted, inspect the unstaged diff and rerun the focused storage and packaging tests. This iteration creates no dataset state to recover.

## 2026-11-30 — Output storage preflight

- Added an installable read-only Linux API that uses the opened directory's mount ID to check independently confirmed mount values, including at stacked mount points. It rechecks configured raw roots, permissions and capacity before returning the resolved output path.
- Review reproduced a same-mount ancestor redirection between resolution and open. The fix compares the kernel path of the opened directory with the resolved prefix. Retained the test. Callers still need to guard future filesystem writes throughout their lifetime.
- All 42 tests passed in Micromamba, including the source-to-wheel packaging test. In a fresh environment the extracted archive passed the same suite under optimized Python. The installed API checked real Linux mount data and confirmed that missing output paths stay absent. Both configured NYU output roles rejected a deliberately mismatched expected mount. Data access was read-only.
- Six configured raw roots were still readable. RDR2 remains absent with the expected device unconfirmed. No formatter, real-data geometry or visualization ran.

## Previous checkpoint — spatial array validation

- Branch `autonomous-development`, starting HEAD `ee101ab`. The initial worktree was clean. No new answers or reported defects were recorded in USER_REVIEW.md. The controller can checkpoint the reviewed changes directly from the worktree.
- Resume with the [array validator example](../README.md#validate-a-sample) and [validation evidence](QUALITY.md#2026-11-30-spatial-array-validation-evidence). Next implement runtime storage checks using temporary fixtures before enabling any writer. The [NYU audit](../docs/datasets/nyu-depth-v2.md) still governs the labeled depth frame and pixel convention.

## 2026-11-30 — Spatial array validation

- Added `ds_utils.sample.validate_sample_arrays` for the shared RGB, metric range, ray and mask grids in the v1 sample draft. The analytic test projects a non-square set of points in an asymmetric camera and checks the float32 grid against the scalar reference.
- Review found that checking a subclass's reported dtype before inspecting its underlying array could admit an invalid input. Reproduced the acceptance, fixed it and retained the test. Documented ray tolerance, provenance mask relationships and the limits of numerical validation.
- Created the named environment in temporary Micromamba roots from the tracked specification, using cached conda-forge archives and cached NumPy wheels. All 30 tests passed on NumPy 1.26.4 and 2.2.6. On 2.2.6, all 30 also passed with optimized Python and from the extracted source archive. The installed validator passed the README example and rejected an invalid depth sentinel. See QUALITY.md for details.
- Rechecked the configured storage roles. Six raw roots were readable, bounded NYU RGB and depth field reads succeeded, and RDR2's intended volume is still unresolved. Hypersim's output directories were absent in the current check. All dataset access was read-only.

## Previous checkpoint — scalar packaging

- Branch `autonomous-development`, starting HEAD `d9bdab7`. The controller had already checkpointed storage and geometry work in `6d4513d`. The working tree was clean at session start. The packaging changes are left unstaged for the controller.
- A separate camera-convention update appeared in `AGENTS.md` during the session. It agrees with the existing sample contract and geometry tests. The file was preserved and is outside this packaging checkpoint.
- Resume with [the environment and test instructions](../README.md#install-and-test). Review `git status --short` for interrupted work before making edits. There were no new answers or reported defects in USER_REVIEW.md.
- Next verify an array-capable Mamba environment and add executable array and mask validation against the [v1 sample draft](../docs/sample-contract-v1.md) using synthetic fixtures. The [NYU audit](../docs/datasets/nyu-depth-v2.md) describes the evidence still needed before applying v1 geometry to its labeled depth fields. Keep actual output writes gated on runtime storage checks.

## 2026-11-30 — Installable scalar geometry

- Added the named Mamba environment, Python packaging metadata and a tested local install example. The alpha wheel exposes `ds_utils.geometry` with zero runtime dependencies. Its source archive includes the checkout configuration and documentation needed to rerun tests. Both artifacts exclude machine-specific settings and legacy formatter and viewer code.
- The first source archive omitted `config.py` even though it carried its tests. Added an explicit source manifest and a regression test that builds a wheel from the archive. Temporary mutations demonstrated that the test detects a missing `config.py` and inclusion of a dummy `config_local.py`.
- A direct channel solve failed on sandbox DNS. Used the installed Micromamba with a temporary root, cache and a local index of existing cached conda-forge archives. The named environment ran all 21 tests and the installed example. Default home registration and cache writes were blocked. No existing environments or dataset directories were modified.
- Rechecked all configured storage roles and read one location from each of the three labeled NYU fields. Six raw roots were readable. RDR2 path and mount identity remain unresolved. No reference converter, GUI or real-data geometry ran. See QUALITY.md for commands and limits.

## 2026-11-30 — Crop and resize calibration

- Recovered and reran the 15 existing tests. Reviewed the unanswered NYU crop and RDR2 questions. No new feedback was recorded. Six configured raw roots were readable, and the RDR2 paths were still absent with their nearest existing directories on the root filesystem. Read one RGB/depth location from NYU again without writing to dataset storage.
- Selected the scalar resize calibration task because the Python environment lacks NumPy for the planned array validator. Added separate horizontal and vertical scaling with the half-pixel convention. The documented API accepts `(height, width)` pairs and composes with crop calibration.
- Review reproduced loss of the `-0.5` boundary coordinate at an extreme ratio. Evaluating the transform relative to the boundary fixed it. The method preserves the principal coordinate exactly on an unchanged axis. The regression and mutation results are in QUALITY.md.
- The checkpoint remains in the working tree. The resize applies to calibration. Array sampling and real-data geometry still need validation before any adapter adopts it.

## 2026-11-30 — Canonical pinhole geometry

- Recovered and reran the nine storage tests before editing. Confirmed seven configured datasets, six readable raw roots, and the same unavailable RDR2 paths. The feedback log carried an unanswered RDR2 question and no reported defect.
- Added a scalar, standard-library geometry reference and a draft v1 contract. It models zero-based pixel centers, Y-down camera coordinates, Z-to-range conversion, and crop offsets. The contract distinguishes source observations, geometry validity and filling. It adopts the reference scripts' normalized float32 RGB and metric range for the draft, with distinct mask fields and no minimum coverage requirement.
- Analytic fixtures passed, including known off-axis 3D points, asymmetric calibration, a crop, and invalid input rejection under both ordinary and optimized Python. Temporary mutations showed the tests detect a half-pixel offset, using Z directly as range, and skipping the principal point shift. See QUALITY.md for commands and counts.
- Reviewed the authors' NYU toolbox via mirrored source. Recorded the mismatch between rectification and RGB back-projection origins, the different toolbox and adapter crop bounds, and the depth-camera scalar stored by the projection routine. A limited read-only scan of three labeled frames confirmed differences between the paired fields even at observed locations. The draft now says explicitly that an observation mask carries no guarantee that the stored depth equals the source measurement. No dataset outputs were produced.
- No Git checkpoint could be created because `.git` is mounted read-only. Tests, documentation and the worktree changes remain available for recovery.

## 2026-11-30 — Storage configuration recovery

- The transition to local `dataset_paths` dropped absolute-path and overlap checks. An isolated import reproduced acceptance of both relative output and an output nested below another dataset's raw root. The fix validates every role, resolves paths for overlap comparisons, and retains the configured paths for callers.
- Review reproduced Python 3.14 accepting a symlink loop under non-strict resolution. Validation now uses strict resolution for existing paths and permits missing paths for unacquired data or future destinations. Tests cover symlink loops, aliases, non-directory ancestors, both nesting directions, each output role, and no directory creation.
- Six configured raw roots were readable. Verified the NYU labeled file's HDF5 metadata and bounded reads without writing to any dataset. The formatter launch failed at `import h5py`. No supported converter or UI workflow ran.
- Configuration validation checks paths at import time. Mount identity, writable destination, free-space checks, changed symlinks and bind-mount aliases remain release gates for a writer. Legacy formatter and preview scripts still require migration to the current configuration.

## Iteration entry template
### Date / task / commit
- Objective and rationale:
- Changes:
- Verification commands and actual results:
- Independent review findings and resolution:
- Decisions and alternatives:
- Unverified assumptions / blockers:
- Next action:
