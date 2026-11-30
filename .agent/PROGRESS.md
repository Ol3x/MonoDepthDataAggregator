# Persistent development log

## Resume checkpoint
- Branch `autonomous-development`, HEAD `dc03c34`. Verified storage and geometry work remain unstaged. Prior `git add` failed to create `.git/index.lock`. This iteration confirmed that the `.git` mount is still read-only.
- The starting tree had edits to `AGENTS.md`, `config.py` and `config_local.example.py`. The configuration edits were the basis of this recovery. Preserve the separate `AGENTS.md` edits and the ignored `config_local.py`.
- Resume by rerunning `python -m unittest discover -s tests -v` and reviewing `git diff` and `git status --short`. `ds_utils/geometry.py`, `tests/test_geometry.py` and `docs/sample-contract-v1.md` are new. The NYU page and `.agent` records include evidence from both iterations. Checkpoint the verified storage and geometry work on the development branch when Git metadata is writable. Review the untracked files before staging and exclude `AGENTS.md` and local data/configuration.
- Next action is to implement executable array and mask validation against the [v1 sample draft](../docs/sample-contract-v1.md) with a synthetic fixture. The [NYU audit](../docs/datasets/nyu-depth-v2.md) explains the evidence still needed before applying the v1 geometry to its labeled depth fields. Keep actual output writes gated on runtime storage checks.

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
