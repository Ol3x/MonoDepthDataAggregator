# Quality and verification ledger

## Large-catalog curation startup — 2026-12-01

- Against the configured data roots, launched the real Tk curation window with
  a cold project-side index. First Tk update took 406 ms; background metadata
  indexing completed in 7.4 s for 7,637 readable archives. One Hypersim
  identity row pointed to a missing NPZ and was retained as an index error.
- Built a temporary synthetic SQLite catalog with 20,000,000 sample rows
  (7.4 GiB). Release, hierarchy and three-sample keyset-page queries took
  0.20 ms, 0.17 ms and 0.17 ms respectively; the Tk window reached its first
  update in 213 ms. This measures catalog query/startup cost only and does not
  count as real-data support or validate the NPZ backfill path at that scale.
- `env MPLCONFIGDIR=/tmp/mdda-mpl-config MDDA_TEST_DESKTOP=1
  .../bin/python -m unittest discover -s tests -v` passed all 114 tests,
  including both desktop GUI tests and package construction. The local
  environment Python was invoked directly because Micromamba's lock path was
  unavailable. `git diff --check` and `compileall` also passed.
- Supported-sample and fully processed dataset counts did not change. The
  configured catalogs are backed by the local project cache; new standardized
  samples write their hierarchy index into the already-verified sample catalog.

## Hypersim inferred central ray map — 2026-12-01

- Added a fail-closed fallback for frames with unrendered pixels and no local
  author calibration CSV. It fits a 3×3 projective central ray map to at most
  20,000 rendered world-position directions, reserves a deterministic 20%
  spatial holdout, and requires every rendered direction to agree within the
  existing 0.002 vector-distance threshold. The fitted matrix, pixel counts
  and measured residuals are stored in that sample's preprocessing metadata.
- The authors' calibration CSV was read from the official
  [Hypersim repository](https://github.com/apple-aiml-research/ml-hypersim/blob/main/contrib/mikeroberts3000/metadata_camera_parameters.csv)
  into `/tmp` for an independent comparison; no raw files changed. The
  temporary comparison file's SHA-256 was
  `0b40e0884ba2458e7bdcdbb27de46a4ec6eacbfbbb4ef0d70188d78098cebdc9`.
  Fresh adapter conversions of `ai_001_002/cam_00/frame.0009` and
  `ai_001_003/cam_00/frame.0036` used the inferred path. Maximum ray-map
  differences from the authors' matrix were 0.00103 and 0.000648, while
  held-out fit residuals were 0.00101 and 0.000704. Their valid masks and NaN
  ranges were preserved.
- Negative comparison: `ai_001_005/cam_01/frame.0024` has 0.00367 maximum
  disagreement with the official matrix and 0.00360 with the inferred map;
  both exceed the same threshold, so this frame remains rejected.
- The combined focused run `python -m unittest tests.test_hypersim
  tests.test_standardize tests.test_packaging -q` passed all 13 tests,
  including recovery of a synthetic central projective map and rejection of
  too few observations and a non-projective direction field.
- The active standardization replay published inferred-ray archives for
  `ai_001_002/cam_00/frame.0009` and `ai_001_003/cam_00/frame.0036`. Reopened
  both through the canonical reader; every array and provenance field matched
  fresh raw conversions exactly.
- Rendered the first archive through the standard RGB, Euclidean-range and
  full-resolution point-cloud preview. Visual inspection showed a coherent
  room layout and 786,431 cloud points, with the single unrendered pixel kept
  invalid.
- The full standardizer was resumed. The Hypersim catalog reached 6,088
  samples while the stopped pass had traversed 6,500 of 73,403 candidates;
  this includes 4,137 additional archives beyond the prior interrupted pass.
  This is partial processing and does not count as a completed dataset. The
  1,449-frame NYU release and 100-frame iBims-1 core remain complete.
- Following the user's request to stop, the active standardizer was
  interrupted cleanly after its current progress poll. Atomic publication and
  catalog identity make the next `python -m standardize` run resumable.
- Added periodic `successful`, `failed`, and `remaining` counts to batch
  progress output. Two focused tests verify the count arithmetic and bounded
  failure examples. The source-distribution test initially exposed a missing
  `docs/development/README-legacy-workflows.md`; added the development-doc
  manifest entry, after which `tests.test_packaging` passed.

## Fresh standardization replay — 2026-12-01

- The standard `python -m standardize` pipeline confirmed the 100-sample
  iBims-1 core catalog and freshly published all 1,449 configured NYU labeled
  frames from raw data.
- Reopened all 1,449 NYU archives and freshly regenerated each source frame.
  Every archive's arrays, identity and provenance metadata matched exactly;
  zero failures. This verifies the new publication run against raw data, not
  only the earlier catalog.
- Hypersim replay is ongoing and partial. At the latest inventory it contained
  509 samples of 73,403 candidate color frames. Frame failures explicitly
  include missing calibrated rays when unrendered pixels lack the optional
  camera-parameter CSV and source range/world-position disagreement. No
  tolerance was relaxed. WMGStereo had not yet been reached. These partial
  catalogs do not count as fully processed datasets.

## WMGStereo representative integration — 2026-12-01

- Inspected all three local categories and published 100 deterministically
  selected frames from each (300 samples total). Each stored 720 × 1280
  archive was generated through the canonical writer; the identity catalog
  found all 300 with no metadata errors. The saved geometry masks contain
  266,678,308 valid pixels, and the archives occupy 8,018,708,995 bytes.
- A repeat publication freshly reconverted each selected raw frame and
  byte-compared its full archive with the saved archive. All 300 matched, so
  retry behavior is both deterministic and source-backed. No source files
  changed.
- Independently reprojected 240,000 sampled valid disparity pixels across the
  three categories from camera 0 through the published camera-to-world poses
  into camera 1. The 99th-percentile horizontal residual was below 0.00046 px
  per category; maximum vertical residual was below 0.00053 px. This validates
  the sampled geometry and scale, not every released frame or renderer
  accuracy. Two Indoor baseline values are below the paper's nominal 0.04 m
  lower interval but supported by their local camera calibration and
  reprojection. Minor Nature off-axis translation is also within the measured
  reprojection residuals; details and commands are in the dataset note.
- Four focused synthetic regressions passed. The local release has 163,396
  RGB frames; this milestone standardizes a representative subset and leaves
  the remaining frames for incremental conversion.

## Hypersim sequence expansion — 2026-12-01

- Published 97 frames from `ai_001_001/cam_00` to the configured Hypersim
  catalog after confirming the destination was on the intended read-write
  `/dev/sda1` mount, with the expected filesystem root and ample free space.
  Each frame has 786,432 valid pixels (76,283,904 total).
- Reopened all 97 ZIP archives, checked archive integrity, and compared the
  stored metadata and all four arrays exactly against fresh conversions from
  the configured raw release. Every comparison matched.
- Frames 36 and 61 have no matching released `depth_meters` geometry file.
  Frame 39 has a maximum 2.065 mm discrepancy between released range and the
  scaled camera-relative world-position norm (1.94% relative); the existing
  adapter tolerance correctly prevented publication. No tolerance was relaxed.
- No raw files changed. This extends real publication to one scene and camera;
  it does not characterize the full Hypersim release.

## HAMMER local subset audit — 2026-12-01

- The local `.index.txt` contains 775 unique MoGe-format sample directories
  across seven training scenes. Every indexed directory has RGB, 16-bit
  logarithmic depth and normalized intrinsics; all use one intrinsics matrix,
  a 1856 × 832 grid and PNG `unit=1` metadata.
- The authors' paper and release page establish rendered ground-truth depth
  and metric evaluation for HAMMER. The local subset does not retain source
  pose/extrinsics or a recorded preprocessing trace. MoGe documents `unit` as
  a scale factor, not a declaration that values are meters. The legacy
  formatter's Z-depth assumption remains unverified.
- No adapter or standardized HAMMER samples were produced. See
  [the dataset note](../docs/datasets/hammer.md) for what evidence would close
  the gate.

## NYU Depth V2 labeled integration — 2026-12-01

- The calibrated inverse projection was audited over all 1,449 local labeled
  frames. For every finite `rawDepths` value in `(0, 10)` (304,610,651
  pixels), the nearest inferred depth-camera pixel center forward-projected
  through the author calibration to the same rounded RGB pixel. Maximum
  coordinate residual before rounding: 0.4514 px.
- The read-only adapter check processed all 1,449 frames and reported exactly
  304,610,651 geometry-valid pixels. Per-frame coverage averaged 68.43%, with
  median 70.58%, minimum 14.89% and maximum 79.29%. Values equal to the
  toolbox's 10 m clamp are excluded as censored.
- Confirmed the configured standardized destination existed on `/dev/sda1`
  (`/run/media/olx/gdrive22tb/datasets/std_mdda`, filesystem root
  `/datasets/std_mdda`), was mounted read-write and had 11.09 TB available.
  The NYU catalog was empty before writing. Published all 1,449 frames using
  the mount-verified atomic writer; the archives occupy 13,357,443,225 bytes.
- Reopened all 1,449 archives, validated every array, and compared arrays and
  provenance metadata exactly against fresh conversions from the labeled
  HDF5 file. All matched. Rendered a real 480 × 640 sample with the standard
  preview, showing RGB, range and a 207,709-point cloud. A real sample also
  passed frozen manifest reading and a project crop with a 50% coverage gate.
- `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -q`
  passed all 100 tests; two interactive Tk tests were skipped because no
  display was available. This includes packaging the new module. The first
  suite run found missing `mdda.py` in the source archive; adding it to
  `MANIFEST.in` fixed the packaging failure.
- The labeled `scenes` field disagrees with the source filename parent for
  250 frames (102 distinct name pairs). The adapter records both values and
  uses the filename hierarchy. Absolute sensor accuracy, observation
  semantics at every nonzero sample, license terms and official split mapping
  remain unresolved.

## iBims-1 archive-to-source audit — 2026-12-01

- Reopened all 100 published iBims-1 archives through the standard browser
  catalog and sample-array reader. Each archive passed canonical array
  validation.
- Independently regenerated each sample from its configured raw RGB, depth,
  calibration and validity-mask files using `ds_utils.ibims.load_frame`.
  Every stored array and all provenance/preprocessing metadata matched the
  regenerated values exactly. This covers the full published core set, not a
  sample or synthetic fixture.
- Read-only check; no dataset files changed. The audit verifies adapter
  repeatability and archive fidelity, but does not establish absolute sensor
  accuracy or observed-versus-interpolated depth semantics (see the dataset
  note).

## DIODE field of view — 2026-12-01

- All ten existing DIODE diagnostic tests passed before edits. The new synthetic test checks horizontal and vertical focal lengths against right-triangle geometry on the native rectangular grid and rejects out-of-domain or unrepresentable angles. CLI checks confirmed exit 2 for mixed focal/FOV inputs, zero horizontal FOV and attempted FOV use outside `fit-3d`.
- Ran the [four read-only CLI comparisons](../docs/datasets/diode.md#checking-the-published-fields-of-view). An independent reviewer used scalar trigonometry and the pixel homography with the same fitted rotations and matches. The resulting broad/narrow medians were 5.832099/0.522077 px indoors and 6.193360/0.489372 px outdoors. Agreement tests projection and scoring on these pairs. Absolute metric scale and the pixel-center origin remain unverified.
- `XDG_CACHE_HOME=/tmp/mdda-session-cache MPLCONFIGDIR=/tmp/mdda-session-cache/mpl OPENBLAS_NUM_THREADS=1 MDDA_TEST_DESKTOP=1 micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -q` passed all 96 tests, including packaging and desktop checks, with zero skips in the persistent named environment.

## DIODE matched depth — 2026-12-01

- Seven existing diagnostic tests passed on the interrupted implementation. Added a 3–4–5 rotated-point oracle for both depth conventions, a fixture covering both masks, zero/nonfinite returns, reprojection cutoff and indistinguishable bearings, and a loader regression for a complex array previously accepted before a lossy float cast.
- Ran the recovered CLI on all three [transfer pairs](../docs/datasets/diode.md#testing-axial-depth-against-range-at-matched-corners). An independent reviewer scored the outdoor validation pair with the pixel homography and a scalar focal-plane length ratio. It reproduced 62 comparisons and median errors of 0.05280135 and 0.00105476 for range and axial depth. The original indoor pitch comparison also reproduced its 17,580 pixels and fractional errors 0.03722 and 0.01550.
- `XDG_CACHE_HOME=/tmp/mdda-session-cache MPLCONFIGDIR=/tmp/mdda-session-cache/mpl OPENBLAS_NUM_THREADS=1 MDDA_TEST_DESKTOP=1 micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -q` passed all 95 tests, including packaging and both desktop tests, with zero skips. Used the existing persistent named environment.

## DIODE coupled rotation — 2026-11-30

- All five pre-existing DIODE tests passed before editing. The two added regressions recover a known compound rotation on asymmetric intrinsics with two false matches, verify those errors still count, and check rejection of repeated bearings and a nonfinite focal length. All seven passed in the named Micromamba environment.
- Exercised the read-only CLI with three fixed focal-length hypotheses on the original horizontal pairs, then used the same 1332 px model on the first additional eligible pair in each of two more scans. All scores, IDs, assumptions and the replay command are in the [DIODE rotation measurements](../docs/datasets/diode.md#transferring-a-coupled-rotation-across-scans). The independent reviewer projected the original outdoor matches using the pixel homography K R K⁻¹, reproducing 0.527629 px median and 107/109 within two pixels. The fitted matrix had determinant 1 and maximum orthogonality residual 6.66e−16.
- `XDG_CACHE_HOME=/tmp/mdda-session-cache MPLCONFIGDIR=/tmp/mdda-session-cache/mpl OPENBLAS_NUM_THREADS=1 micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` ran 92 tests. 90 passed, including packaging, and two opt-in Tk desktop tests were skipped. This iteration changed the command-line diagnostic only.

## DIODE rotation fit — 2026-11-30

- Before editing, the three existing DIODE regression tests passed. The original indoor pitch depth comparison still returned 17,580 pixels, RGB MAE 13.97/255 and median discrepancies of 0.03722 (range) and 0.01550 (Z).
- Exercised the real CLI for both axes on train/indoors and val/outdoor. Froze the indoor parameters for each transfer check. [Exact crop IDs, commands and error counts](../docs/datasets/diode.md#fitting-single-axis-rotations-from-rgb). An independent reviewer reproduced pitch transfer on val/outdoor and obtained 40/42 within two pixels on val/indoors. These results test matched RGB corners only.
- Rotated synthetic 3D points with unequal focal lengths, projected them independently and injected two incorrect matches. The fit recovered both planted signed rotations. Independent review identified a symmetric-column fixture in which roundoff selected 260 px despite an exact focal/angle ambiguity. The regression now checks rejection when an endpoint is numerically indistinguishable from the best fit.
- `XDG_CACHE_HOME=/tmp/mdda-session-cache MPLCONFIGDIR=/tmp/mdda-session-cache/mpl OPENBLAS_NUM_THREADS=1 micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` ran 90 tests in the persistent environment. 88 passed, including packaging, and two opt-in Tk desktop tests were skipped. This change affects the command-line diagnostic only.

## DIODE independent RGB correspondences — 2026-11-30

- Reproduced the previous indoor train baseline before editing. The original CLI still returned 17,580 discriminating pixels and RGB MAE 13.97/255 with the local note, and 6,750 and 6.60/255 with 1.4× focal lengths.
- Ran the RGB-only mode on the same pair with both candidate focal lengths. Rechecked match counts, rounded median errors and two-pixel agreement for all six documented pairs against the final implementation. See [method, source IDs, quantitative results and limitations](../docs/datasets/diode.md#independent-rgb-correspondence-check).
- Independent review reproduced the indoor pitch result, identified a spurious match over 1,000 pixels away and pointed out that pure pitch cannot test horizontal focal length. Level yaw checks on the indoor and outdoor scans now cover that axis under the stated assumptions.
- In the persistent named Micromamba environment, `XDG_CACHE_HOME=/tmp/mdda-session-cache MPLCONFIGDIR=/tmp/mdda-session-cache/mpl OPENBLAS_NUM_THREADS=1 micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` ran 88 tests. 86 passed, including packaging, exact recovery of a planted image translation, rejection of blank and repetitive crops, and asymmetric rotation and behind-camera checks. Two interactive Tk tests were skipped. A display probe reported an X authorization error and was stopped. No GUI code changed.

## Source distribution verification — 2026-11-30

The expanded source-package fixture reproduced a missing tools/check_diode_overlap.py. After including it, the source archive built a wheel offline, installed into an empty target, and imported each packaged module from that target in isolated Python mode. Dependencies came from the existing dedicated environment. All 85 tests passed with desktop checks enabled.

## iBims-1 plane audit — 2026-11-30

Checked 8,540,098 valid pixel-plane comparisons across 96 annotated images. The median of the 244 plane medians was 0.957 mm, with maximum 5.004 mm. Four additional images had no annotated planes. No missing-equation or input issues arose. All 85 tests passed with desktop checks enabled.

## iBims-1 and real mixed aggregation — 2026-11-30

Five independent annotated planes across three real images gave median absolute residuals of 0.79–1.86 mm. Published corridor_01 twice through mount preflight and reused the identical archive. Frozen replay verified four archives from two datasets. The 512 × 384 crop gave iBims-1 coverage 0.999313 and Hypersim coverage 1.0. All 84 tests passed with desktop checks enabled.

## Project processing recipes — 2026-11-30

The three real Hypersim crops each had shape 384 × 512 and coverage 1.0. Compared every cropped array with an independent source slice and reverified the original checksums. All 83 tests passed with desktop checks enabled. Synthetic data exercised rejection and the exact coverage boundary.

## Reading frozen mixtures — 2026-11-30

Executed the README point reconstruction example against the three published Hypersim frames. Each yielded 786,432 points. All 81 tests passed with desktop checks enabled. New fixtures cover optional masks, backward and sideways rays, checksum drift and missing arrays.

## Reproducible selection replay — 2026-11-30

A v1 baseline exported against Hypersim and DIODE verified three real Hypersim archives. A v2 export replayed the same three, including the empty DIODE catalog as an input. All 79 tests passed with desktop checks enabled. A fixture published an additional selected archive and confirmed that replay rejected the drift while frozen verification passed.

## DIODE investigation — 2026-11-30

Inspected four real DIODE crops and compared same-scan depth under two projection hypotheses. Reproduction commands, source references, pixel counts and unresolved calibration evidence are in [the dataset investigation](../docs/datasets/diode.md).

## Paged curation gallery — 2026-11-30

All 78 tests passed with MDDA_TEST_DESKTOP=1 in the dedicated Micromamba environment. The pagination fixture navigated seven frames across two releases, including the final partial page and a return to single-sample inspection. A 1280×800 Tk session loaded the three published Hypersim frames and then selected frame 1. All four image panels populated per frame. One local run took 0.66 s and 0.27 s respectively through Tk update. A separate metadata-only scan of the three archives took 0.51 ms. Constructing a Tk window with 10,000 in-memory identities in 100 scenes took 0.26 s before its first event update. This excludes archive scanning and rendering. Filesystem cache state was uncontrolled.

## Larger hierarchy controls and default inclusion policy — 2026-11-30

Added coverage for project default persistence, explicit rule precedence,
version 1 project compatibility and manifest inclusion from the fallback.
The Tk desktop test exercises the default toggle, one-click inclusion rules,
row override precedence and preview error recovery. All 77 tests passed with
`MDDA_TEST_DESKTOP=1`, including the Tk interaction test. Appearance has not
been reviewed in a human screenshot yet; the maintainer should confirm the
new control size is comfortable.

## Responsive scene navigation — 2026-11-30

All 75 tests passed, with the desktop-only Tk fixture skipped. Changed preview loading to background workers and progressive UI updates. Gallery screenshot and latency on a larger scene remain to be checked manually.

## Polyscope desktop renderer — 2026-11-30

The existing 75-test suite passed before switching rendering backends.
Confirmed the installed Polyscope wheel imports and reviewed its documented
camera direction options. Full desktop Polyscope launch remains to be
visually verified because the automated test session did not exercise the
native OpenGL window.

## Scene previews and WebGL sample view — 2026-11-30

The 75-test suite passed, with one desktop test skipped because the run did
not enable the interactive UI fixture. A synthetic HTML smoke check
confirmed the browser output is a Scatter3d scene containing every valid
point and launches through the system browser hook. Tk scene-gallery
interaction and the browser rendering of a full Hypersim cloud remain to be
visually confirmed.

## Full-resolution point clouds — 2026-11-30

All 75 tests passed with desktop checks enabled. A regression fixture checks
signed coordinates and exact membership above the previous 20,000-point
limit. The live Tk workflow verified all 786,432 points in frame 1,
including rotation and pixel probing. The full automated interaction run
took about nine seconds on this machine, including two screenshots and
manifest verification.

## Camera-facing point cloud — 2026-11-30

All 74 tests passed with desktop checks enabled. The projection regression
checks screen direction and relative depth in both layouts. The live Tk run
checked rotation and the linked probe. The head-on screenshot shows the Z
ticks overlapping because the axis points into the view.

## Scalable desktop font verification — 2026-11-30

- Installed Tk 8.6.13 Xft in the existing named Micromamba environment.
  The package transaction changed only Tk. A screenshot exposed oversized
  text from the original point-size request. Sizing from measured line height
  produced readable controls and a visible preview at 800 × 460 and
  1280 × 700. The live Hypersim curation and manifest check passed.
- All 73 tests passed with `MDDA_TEST_DESKTOP=1` after the font adjustment.

## Desktop text sizing — 2026-11-30

- The named Micromamba environment passed all 73 tests with
  `MDDA_TEST_DESKTOP=1`. The three-frame Hypersim workflow also passed
  keyboard navigation, probe, rotation, project selection and manifest checks.
- Tk reported only the fixed family and resolved 13-, 16- and 18-point
  requests to the same 10-point font. The Micromamba dry run resolved only a
  Tk build replacement. The Xft install and final desktop font appearance
  remain unverified because the existing environment is read-only here.

## Graphical curation recovery — 2026-11-30

- Ran `MDDA_TEST_DESKTOP=1 micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` on the existing display, and repeated with `python -O`. Both runs passed all 73 tests without skips. The desktop fixture covered missing and corrupt archives, project save failures, and preview recovery.
- Launched the browse entry point with `hypersim --gui --project` and a temporary project. Native Tk events moved between frames with the Down key, sampled a pixel, cleared it with Escape, and rotated the point cloud. Dataset inclusion, scene exclusion and frame inclusion selected only frame 1 of the three published frames. Terminal listing agreed, a separate project started empty, and manifest verification reported one archive. SHA-256 checks of all three archives were unchanged.
- Inspected screenshots at 1280 × 700 and 800 × 460. Reduced the embedded cloud zoom so axis labels fit at the smaller size in the default view. Long tree labels can still truncate, with their full text in the detail pane. The desktop run covered one scene and camera. Catalog scaling and desktop behavior on other platforms remain unmeasured.

## Flat archive publication recovery — 2026-11-30

- The existing named Micromamba environment passed all 69 baseline tests.
  The new regression failed on both initial publication and retry when the
  archive was replaced after directory sync. With the fix, normal and
  optimized runs of `python -m unittest discover -s tests -v` each passed
  70 tests with zero skips. Writer fixtures also tested an unrelated nested
  mount, a mount at the archive path, a late mount on retry, directory
  replacement, concurrent writes, and interruption before and after linking.
  Mount edge cases used injected procfs records or descriptor mount IDs.
- Inspected the configured `std` mount independently with
  `findmnt -n --nofsroot -T "$std" -o TARGET,SOURCE,FSROOT`, confirmed it was
  writable and checked free space. The earlier nested mounts under the
  Hypersim output directory were absent in this session. With confirmed mount
  arguments, `python -m ds_utils.hypersim ai_001_001 cam_00 1 2` published
  two 22,808,220-byte archives. A second run produced the same paths, SHA-256
  hashes, inodes and modification times. The prior archive and 17 inspected
  raw files kept their fingerprints.
- Both new archives passed ZIP CRC and metadata checks, and reopening
  preserved the four native-grid arrays exactly. Masks and ranges matched
  the released entity and depth arrays. An independent world-offset oracle
  using each released pose and scene scale measured maximum residuals of
  1.573 mm and 1.340 mm for frames 1 and 2 across all 786,432 pixels each.
  The browse command listed frames 0–2 in order. Both new archives rendered
  with Agg. The browse CLI opened frame 1 at a 1200 × 550 Tk window, where
  native events exercised both image probes, Escape and cloud rotation.
  The reviewed screenshot showed some label crowding after rotation.
- The storage checks are snapshots and assume a stable writer-managed
  directory and mount. Power-loss recovery and larger catalogs remain
  unmeasured. No other scene or camera was newly published in this run.

## Explicit Hypersim frame lists — 2026-11-30

- The persistent Micromamba environment passed the 63-test baseline and all
  66 final tests in normal and optimized Python with zero skips. Ran
  `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v`
  and inserted `-O` before `-m` for the second run. A small HDF5 fixture
  used the public CLI entry point and real writer to test request order,
  fail-fast behavior, argument validation before processing, native-grid
  geometry, and retry preserving the earlier archive's inode and mtime.
- The baseline CLI rejected a second frame. The changed CLI accepted
  `python -m ds_utils.hypersim ai_001_001 cam_00 2 0 1 --check-only` and
  reported all 786,432 pixels valid in each frame in that order. The list
  `1 9999 2 --check-only` exited with status 1 at frame 9999 and left frame 2
  unprocessed.
- Reopened frame 0 from disk and round-tripped frames 1 and 2 in memory.
  CRC, exact array equality and raw validity and depth comparisons passed.
  Independently transformed the reconstructed points to released world axes
  and compared camera-relative offsets in meters. Across all valid pixels
  the maximum residuals for frames 0–2 were 2.105, 1.573 and 1.340 mm.
  Reviewed Agg previews for frames 1 and 2. The study covers a single camera
  and scene. The toy fixture and real data use the same adapter code.
- Live publication with confirmed mount identity returned the nested mount
  error on the first requested frame. Procfs identified protected nested
  mounts under the configured output directory. The preflight and protection
  remain in force. No new real archive was published. Existing output and
  inspected raw fingerprints matched before and after. Tk could not connect
  to either local X11 display, so this session exercised rendering in memory.

## Deterministic selection manifest — 2026-11-30

- The 63-test suite passed in the persistent Micromamba environment. Synthetic
  tests exercised deterministic ordering, independent SHA-256 checks, changed
  and missing inputs, and unreadable catalog entries.
- Two exports from the real Hypersim inclusion project were byte-identical.
  The exclusion project exported zero entries. The saved inclusion manifest
  verified independently after the temporary source project was removed.
- This run covered one published archive. Throughput at larger scale and
  aggregation filters or transforms remain unmeasured.

## Project-scoped terminal curation — 2026-11-30

- Ran the named Micromamba environment's unittest discovery with 58 passing
  baseline tests and 61 passing after the change. New tests cover selection
  precedence, project isolation, interrupted replacement, corrupt state and
  protected paths. The packaging test built the source archive and wheel
  with the new terminal modules.
- Ran the browser in fresh subprocesses against the published Hypersim frame.
  Verified default exclusion, dataset selection, scene exclusion, exact sample
  selection, clearing overrides and an independently excluded project. The
  archive's inode, length and modification time were unchanged.
- Selection was exercised through the terminal. No graphical selection or
  aggregation check was performed in this iteration.

## Published sample browsing — 2026-11-30

- Ran `micromamba run -n monodepth-data-aggregator python -m unittest discover
  -s tests -q`. All 58 tests passed, including metadata-only traversal and
  diagnostics for damaged, unsupported and symlinked archive entries.
- Listed the published Hypersim sample under `ai_001_001 / cam_00`. Opened
  its exact source ID through the browse CLI and drew the four axes in a
  TkAgg window, which closed on a test timer. This iteration did not
  repeat the prior native mouse and keyboard interaction checks.
- Directory scanning and sorting have only been exercised on a single
  real archive. No large-catalog performance measurements were made.

## Published Hypersim frame and pixel probe — 2026-11-30

- The documented `python -m ds_utils.hypersim` publication command using
  independently inspected mount fields wrote one 22,808,220-byte archive.
  Repeating the command preserved the inode and modification time. ZIP CRC
  checks and metadata comparison passed. Reopened arrays exactly matched
  the in-memory adapter result at all 786,432 pixels.
- Reprojected the saved range and rays with the released orientation and
  compared the resulting metric offsets with the released position map and
  camera center. Maximum Euclidean residual was 2.105 mm.
- Opened the saved archive in a 1000 × 560 TkAgg window. Native Tk events
  selected a range pixel, set its linked RGB and XYZ markers, cleared the
  probe with Escape and rotated the cloud. Reviewed the rendered PNG and
  verified the highlighted point remained visible over the cloud.
- The named Micromamba environment passed the 56-test baseline and all
  57 tests with the new probe, including under `python -O`. The new regression
  covers a non-pinhole ray with negative Z and a pixel with missing range.
  No curation or aggregation workflows exist to exercise in this preview.

## Standalone archive preview evidence — 2026-11-30

- The persistent `monodepth-data-aggregator` Micromamba environment passed all
  56 tests before and after the change. The preview command displayed help and
  exited with status 1 and a concise error for a non-ZIP input.
- Loaded Hypersim `ai_001_001/cam_00/0` from the configured raw root. The
  archive reader returned display arrays equal to the originals after an
  in-memory ZIP round trip. A Matplotlib Agg draw rendered RGB, range and a
  cloud containing 19,661 sampled points from 786,432 valid pixels. The new
  command's interactive desktop session remains unverified.

## 2026-11-30 Hypersim calibration evidence

- `micromamba create --yes --file environment.yml` succeeded on the approved
  retry. The persistent environment uses Python 3.10, NumPy 2.2.6, h5py
  3.16.0 and Matplotlib 3.10.9. `micromamba run -n monodepth-data-aggregator
  python -m unittest discover -s tests -q` passed 55 baseline and 56 final
  tests with a writable process cache.
- The check-only command passed on frame 0 of `ai_001_003/cam_00` and
  `ai_007_005/cam_00` with two rows transcribed from the authors' camera
  table. An independent matrix computation found maximum rendered-ray L2
  differences of 0.0004643 and 0.0004168. All 35,345 invalid ranges in the
  first frame were NaN and their directions agreed within 1e-7. Supplying
  calibration for the fully rendered frame preserved its arrays and metadata.
  Both archives round-tripped in memory and both figures rendered with Agg.
- The six accessible datasets have configured raw, std and std_viz roots
  on read-only mounts. The Hypersim std directory was empty. No dataset
  files were written and no interactive UI check ran this iteration.

Record observed evidence here. The first executed baseline is dated below.

## Validation levels
- Unverified: no supporting execution or convention audit.
- Synthetic-tested: independently specified synthetic tests passed; not evidence of real dataset conventions.
- Real-data checked: documented representative samples checked against source-backed expectations; record scope and limitations.
- Regression-tested: relevant independent automated checks retained and passing. This complements rather than replaces the levels above.

## Dataset ledger
| Dataset/release | Convention sources | Synthetic checks | Real-data scope | Known limitations | Status |
|---|---|---|---|---|---|
| iBims-1 core raw | [Released format, evaluator and plane audit](../docs/datasets/ibims-1.md) | Generic array/schema checks | All 100 core images converted; all 244 released plane equations audited; one saved archive reopened and rendered | Absolute sensor accuracy and observation/interpolation semantics are unknown; plane annotations cover only part of each image | Real-data checked |
| NYU Depth V2 (labeled) | [Release, toolbox projection audit and local field evidence](../docs/datasets/nyu-depth-v2.md) | Generic scalar geometry only | Calibrated projection correspondence across all 1,449 frames; every current archive reopened, array-validated and matched against fresh raw conversion | Absolute Kinect accuracy, sub-clamp observation semantics, official split mapping and license terms remain open | Real-data checked |
| WMGStereo-150k | [Released calibration and independent reprojection](../docs/datasets/wmg-stereo.md) | Geometry and mask regressions | 300 deterministic samples across all three categories byte-matched fresh conversion; 240,000 sampled valid disparity pixels reprojected with subpixel residuals | Full release remains partial; renderer accuracy and all-frame geometry are not established | Real-data checked within the representative cohort |

| Hypersim public image release | [Release and per-scene calibration](../docs/datasets/hypersim.md) | Analytic rotated pose and rejection cases | 97 frames published and archive-to-source checked; two additional scenes checked in memory for lens shift and unrendered pixels | Publication exercised on one scene and camera | Real-data checked within the documented scope |
| HAMMER local MoGe subset | [Author sources and local-format audit](../docs/datasets/hammer.md) | Not applicable | 775 local entries inspected; no canonical arrays generated | Physical depth unit, depth quantity, calibration lineage and image processing unresolved | Conversion gated |

Add rows only for actual adapters or explicitly planned integrations. Link to detailed dataset documentation in `docs/datasets/` once created.

## Check matrix
| Area | Expected evidence | Current result |
|---|---|---|
| Install and imports | Clean environment command and result | Micromamba environments, source archive, wheel and installed geometry and sample imports verified. Legacy NYU formatter remains unsupported |
| Geometry | Independent analytic fixtures, off-axis rays, crop/resize, reprojection | Scalar pinhole, crop and half-pixel resize calibration synthetic-tested. Array resampling and alignment pending |
| Schema | Shape/dtype/range/units/mask validation and invalid-input tests | [v1 spatial array checks](../docs/sample-contract-v1.md#array-validation) synthetic-tested. Calibration correspondence, units and metadata need independent evidence |
| Conversion | Determinism, duplicate handling, restart, errors and atomicity | Synthetic publication and retry checks passed. Real Hypersim archive round-tripped in memory |
| Hierarchy | Stable source IDs and logical hierarchy preservation | Unknown |
| Visualization | Actual executed UI/CLI workflows, alignment and screenshots where possible | Real Hypersim RGB, range and point cloud rendered. TkAgg mouse-drag rotation verified |
| Curation | Selection persistence, override semantics and project isolation | Unknown |
| Aggregation | Reproducible manifests, independent mixtures, missing-source detection | Unknown |
| Security and privacy | Read-only inputs, safe paths and loading, no secret/data commits | Linux output preflight verifies an exact expected mount, resolved raw boundaries, permissions and free space. Synthetic bind fixtures and live read-only checks passed. Writer integration pending |
| Performance | Recorded workload, environment, timings and memory | Unknown |
| CI | Workflow execution result or explicitly local-only verification | Unknown |

## 2026-11-30 evidence

- `python -m unittest discover -v` before adding tests ran zero tests. A separate isolated import demonstrated both target validation failures against the starting working tree.
- `python -m unittest discover -s tests -v` passed nine configuration tests. Temporary directory and symlink fixtures cover lexical and resolved overlap, missing destinations, invalid ancestors, no local configuration, and preservation of configured paths.
- `python -I -S` with the repository on `sys.path` loaded all seven local entries, whose roles and `Path` values matched `config_local.py` after `expanduser()`. Six raw roots were readable. No raw or output directories were written.
- The same isolated interpreter loaded and validated all nine example entries. `git diff --check` passed. `git add` failed because `.git/index.lock` could not be created on the read-only filesystem.
- `h5dump -H` on selected labeled NYU datasets and a one-location hyperslab read of `/images`, `/depths` and `/rawDepths` succeeded. No geometry or visual alignment validation ran. See the [dataset inspection record](../docs/datasets/nyu-depth-v2.md).
- `python -m format.nyuv2.format_nyuv2` stopped with `ModuleNotFoundError: No module named 'h5py'`. The reference also depends on absent `numpy` and imports an external geometry module. Conversion, visualization, curation and aggregation remain unverified.

## 2026-11-30 geometry evidence

- `python -m unittest discover -s tests -p test_geometry.py -v` initially failed to import the absent geometry module. After implementation, `python -m unittest discover -s tests -v` passed all 15 tests, including six analytic and invalid-input geometry tests. The independent numeric oracles include a 7 m range for the point `(2, 3, 6)` and known points on a `Z=12` plane in a non-square crop.
- `python -O -m unittest discover -s tests -p test_geometry.py -v` passed six tests with runtime validation active. `python -I -S` imported the geometry module from the explicit repository path and returned `(0.0, 0.0, 1.0)` at the principal point without third-party packages. A temporary copy of the tests detected all three reviewed mutations to pixel-center, depth and crop equations via assertion failures.
- Executed a binary `h5dump` read of both NYU depth arrays at HDF5 starts `{0,724,1448},41,45`, stride `1,100,75` and count `1,6,6`. Compared 108 locations using standard-library float unpacking. Filled values were all finite and positive. Thirteen zero raw values had positive filled depth. Of 95 finite positive raw entries, 51 differed from their filled values by more than 1 mm and four by more than 1 cm. This is a three-frame spot check of stored values. NYU metric geometry, reprojection alignment and conversion did not run.
- Inspected toolbox source using the public mirror after the web reader could not unpack the official ZIP and the shell could not resolve the source host. Local RGB calibration values matched the reference script. The exact labeled MATLAB preparation path remains unverified. See the [NYU evidence and interpretation](../docs/datasets/nyu-depth-v2.md).
- `git diff --check` and separate whitespace checks for all five untracked files passed. Staging the verified geometry files failed because the `.git` mount is read-only.

## 2026-11-30 resize calibration evidence

- Baseline `python -m unittest discover -s tests -v` passed the 15 recovered tests. The new resize tests initially failed because the method was absent. The first implementation then failed the boundary precision regression with `0.0` instead of `-0.5` at a `10**17` axis ratio.
- Final `python -m unittest discover -s tests -v` passed 20 tests, and `python -O -m unittest discover -s tests -p test_geometry.py -v` passed all 11 geometry tests. The analytic fixture reconstructed `(2, 3, 6)` at a 7 m range after a crop and independently scaled horizontal and vertical axes. Tests also checked ray correspondence at fractional positions, singleton targets, unchanged axes and invalid shapes or extreme arithmetic.
- The [human evaluation example](USER_REVIEW.md) printed `7.000 m` and `(2.0, 3.0, 6.0)`. An isolated `python -I -S` import with the repository on `sys.path` also resized a `(6, 8)` grid to `(3, 16)` and returned the expected calibration `(16.0, 3.0, 7.5, 1.0)`. Temporary mutations omitting the half-pixel shift, swapping axis scales and rounding the principal point each triggered a test assertion failure.
- Read `/images` at `0,0,41,45` with count `1,3,1,1` and `/depths` and `/rawDepths` at `0,41,45` with count `1,1,1` using `h5dump -d … -s … -c …` on the configured NYU labeled file. All three hyperslabs were readable. This was a storage check. No real-data resize, alignment or conversion ran, and there were no dataset writes.
- `git diff --check` and whitespace checks for all five untracked files passed. `findmnt -T .git -n -o OPTIONS` confirmed the read-only mount. The verified files remain in the worktree.

## 2026-11-30 packaging evidence

- Baseline `python -m unittest discover -s tests -v` passed all 20 existing tests before edits. Final `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` and its `python -O` counterpart passed all 21 tests each with zero skips on Linux x86-64 and Python 3.10.22. These commands used an explicit temporary Mamba root and writable process cache.
- `micromamba create --file environment.yml` completed with Micromamba 2.9.0 using `--offline` and a local channel alias for the read-only conda-forge archives available in the local cache. A temporary flat index came from the cached packages' repodata records. The installed build tools were pip 26.2.1, setuptools 84.0.0 and wheel 0.48.0. A direct online dry run failed to resolve the conda-forge host. The home registry and default process cache were read-only, so validation used a temporary root and an explicit writable `XDG_CACHE_HOME`. The package set is described by the environment file rather than a cross-platform lock. The online solve, Mamba CLI variant and other platforms were not tested.
- `python -m pip install --no-index --no-build-isolation --no-deps .` in the dedicated environment built and installed the alpha wheel from a temporary checkout. From outside the checkout, `python -I` confirmed the module came from that environment and the README example printed `7.000 m`. `python -m pip check` reported no broken requirements. The installed wheel shipped the MIT license and only the geometry module and its package initializer, with no declared runtime dependencies.
- The initial source archive included `tests/test_config.py` without `config.py`. The [packaging regression](../tests/test_packaging.py) now builds the source archive and a wheel from it, checks source prerequisites, verifies the wheel modules and license, and uses dummy local-config and legacy-helper files to check exclusions. The test failed as intended when `config.py` was omitted and when the dummy local config was added to the manifest in temporary copies.
- Extracted a fresh archive built from a temporary checkout and ran `python -m unittest discover -s tests` with the same Micromamba environment. All 21 tests passed. `git diff --check` and whitespace checks of the five added files passed.
- Rechecked the nine dataset entries and all configured storage roles. Six configured raw roots were readable. The RDR2 paths were absent and their nearest existing ancestors were on the root filesystem. For the configured NYU labeled file, `h5dump -d … -s … -c …` successfully read one matching RGB and depth location from `/images`, `/depths` and `/rawDepths`. No dataset outputs were written. Array validation, full real-data convention checks, conversion and visualization did not run.

## 2026-11-30 spatial array validation evidence

- The 21-test baseline passed in the prior dedicated Micromamba environment. The new `test_sample.py` initially failed to import the missing validator. Review then reproduced acceptance of a uint8 array subclass reporting float32. Inspecting the underlying array's dtype fixed the regression.
- In fresh Linux x86-64 Micromamba 2.9.0 environments with Python 3.10.22, `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` passed all 30 tests on NumPy 1.26.4 and 2.2.6, with zero skips. The `python -O` variant passed all 30 on 2.2.6. Environment creation used `micromamba create --no-rc --offline --channel-alias file://… --file environment.yml` with an existing local index of conda-forge archives, `PIP_NO_INDEX=1` and `PIP_FIND_LINKS` pointed at a cached NumPy wheel. The sandbox blocked home environment registration. The temporary Mamba roots and process caches were writable. Online resolution, other platforms and the full dependency version range were not tested.
- The non-square 2 × 3 fixture uses known points on a 6 m axial plane and independent distances, including 7 m metric ranges. It checks scalar rays and reconstructs the expected points. Additional fixtures checked byte order, strided read-only inputs, zero valid coverage, conflicts between provenance masks, and rejection of malformed arrays. Four isolated mutations were each detected by assertion failures. They allowed zeros at missing pixels, allowed backward rays, skipped the unit-length check, and allowed simultaneous observed and filled flags.
- Built the source archive in a temporary checkout and installed it with `python -m pip install --no-build-isolation --no-deps` in the 2.2.6 environment. `python -m pip check` passed. From outside the source checkout, the installed library ran the README sample successfully, rejected a zero missing-depth sentinel, and returned `7.000 m` for the scalar example. The first README example check exposed a missing here-document terminator, which was added before rerunning. All 30 tests passed from the extracted source archive.
- Six configured raw directories were readable. The configured `std` and `std_viz` directories were absent, including Hypersim's. RDR2's roles were absent and their nearest existing ancestors were on the root filesystem. The NYU labeled file passed a read-only one-location `h5dump -d … -s … -c …` check for `/images`, `/depths` and `/rawDepths`. The validator was tested on synthetic arrays. Real-data conventions, conversion and visualization remain unverified.

## 2026-11-30 output storage preflight evidence

- Baseline `micromamba run -n monodepth-data-aggregator python -m unittest discover -s tests -v` passed all 30 existing tests. After implementation, the same command passed all 42 tests, including 12 new storage tests, with zero skips on Linux x86-64. The fixtures cover a missing intended mount, wrong mount source and filesystem root, nested mounts, symlink and bind aliases, read-only status, permission denial, free inodes and available bytes. Bind cases use synthetic Linux mount tables with real temporary directory descriptors.
- Review installed a real symlink to a raw directory at the last moment before opening a resolved output ancestor. The regression failed against the initial preflight and passed with a comparison between the resolved prefix and the opened descriptor path. The check is a snapshot. Future writers still need to constrain child paths and handle races and write-time errors.
- Created a fresh named Micromamba 2.9.0 environment from `environment.yml` using a temporary writable root and process cache, an offline conda-forge index, and a cached NumPy 2.2.6 wheel. The default home registry could not be used under the sandbox. The environment used Python 3.10.22. In the extracted source archive, `micromamba run -n monodepth-data-aggregator python -O -m unittest discover -s tests -v` passed all 42 tests. The build regression verified source and wheel contents. Installing the archive and running `python -m pip check` succeeded.
- From outside the checkout, `micromamba run -n monodepth-data-aggregator python -I` ran the installed preflight on temporary `std` and `std_viz` destinations on `/tmp`. Both stayed absent. The API rejected a missing mount, wrong source, raw-root overlap, a byte budget larger than the filesystem, and the existing read-only `/sys` volume. Mount values for these checks were inspected with `findmnt --mountpoint … --noheadings --nofsroot --output TARGET,SOURCE,FSROOT`. The README shell example also passed for both roles using a temporary configuration and the inspected mount values.
- Both configured NYU output roles were passed to the preflight with a deliberately wrong mount. Both raised a mount mismatch and stayed absent. The discovery pass found six readable raw roots and the same absent RDR2 paths on the root-filesystem fallback. A one-location read with `h5dump -d … -s … -c …` succeeded for `/images`, `/depths` and `/rawDepths`. There were no dataset writes, successful checks of real output writability, real bind mounts created, or converter and UI runs.

## Native-grid and central-camera evidence

- The targeted geometry baseline passed 11 tests before removing five tests exclusive to the retired API. All 51 remaining tests passed in normal and optimized Python in the named Micromamba environment, created in temporary storage from cached conda-forge packages and NumPy 2.2.6. Tests cover signed and zero Z rays, a writer round trip without intrinsics, and preservation of the existing pinhole crop geometry. No real conversion or UI workflow ran.

## Evidence record template
- Date, commit or diff, scope and environment:
- Command / workflow actually executed:
- Result (pass/fail/skipped/not run), counts if relevant:
- Independent oracle or source reference:
- Artifact path or reproducible fixture:
- Limitations and remaining risk:

## Review gates
Before marking a task complete, ensure requirements are satisfied, relevant tests actually ran, regressions are addressed, scientific assumptions are documented, unrelated user changes are preserved and limitations are stated. Report skipped checks separately. A failed gate returns the task to PLAN.md unless explicitly blocked. Never conflate a passing synthetic test suite with real-data validation.


## 2026-11-30 Hypersim real-frame evidence

- The named Micromamba environment passed `python -m unittest discover -s tests -q`
  before and after changes, with 51 and 55 tests respectively.
- `python -m ds_utils.hypersim ai_001_001 cam_00 0 --check-only` converted
  786,432 valid pixels. The 22,808,220-byte v1 ZIP round-tripped in memory with
  exact array equality. A separate half-pixel ray oracle used the authors'
  published scene matrix. See the dataset page for point and range differences.
- Inspected Agg RGB, depth and cloud rendering. Launched a TkAgg window at
  1300 × 500 and verified that synthetic mouse drag changed the cloud view.
  Hierarchy, selection and project isolation are still pending.
- Tried the real publication command using the confirmed mount identity.
  Storage preflight reported a read-only output mount. No dataset output
  was written. The Git metadata mount is also read-only.

## 2026-12-01 iBims-1 core publication

- Confirmed the configured raw core imagelist contains 100 images. Before
  writing, inspected the configured `std` path with `findmnt` and `df`: it is
  on `/dev/sda1`, filesystem root `/datasets/std_mdda`, mounted read-write
  with 11 TiB available. The destination directory already existed.
- Added `--all` and multi-stem processing to the iBims-1 adapter. It processes
  source order, stops on the first failure and relies on the existing
  deterministic, atomic writer for safe retry. Published all 100 images to
  the configured iBims-1 `std` path. The resulting catalog has 100 ZIP
  archives (851 MiB); the first archive already present was reused.
- Opened all catalog metadata through the standard browser reader: 100 entries,
  zero catalog errors. Reopened `corridor_01`, validated its spatial arrays,
  and rendered the real RGB, range and full point cloud with Agg: 480 × 640,
  306,965 valid points. The existing independent plane audit covered all 100
  images and 244 equations (see the iBims-1 page).
- Reproduce with `python -m ds_utils.ibims --all --check-only`, then supply
  the independently inspected mount values as documented in
  `docs/datasets/ibims-1.md`. No automated test suite was run in this session.
- Limitations: plane annotations do not establish absolute sensor accuracy;
  observed versus interpolated source depth remains unspecified. No dataset
  acquisition or raw-data modification occurred.
