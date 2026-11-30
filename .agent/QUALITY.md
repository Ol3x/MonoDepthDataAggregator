# Quality and verification ledger

Initial state: no checks have been executed by the author of this setup. Agents must replace unknowns with observed evidence, not assumptions.

## Validation levels
- Unverified: no supporting execution or convention audit.
- Synthetic-tested: independently specified synthetic tests passed; not evidence of real dataset conventions.
- Real-data checked: documented representative samples checked against source-backed expectations; record scope and limitations.
- Regression-tested: relevant independent automated checks retained and passing. This complements rather than replaces the levels above.

## Dataset ledger
| Dataset/release | Convention sources | Synthetic checks | Real-data scope | Known limitations | Status |
|---|---|---|---|---|---|
| NYU Depth V2 (release to verify) | Human reference script supplied; primary sources pending | Not run | Not run | Depth/ray/mask/crop conventions and recovery pending audit | Unverified |

Add rows only for actual adapters or explicitly planned integrations. Link to detailed dataset documentation in `docs/datasets/` once created.

## Check matrix
| Area | Expected evidence | Current result |
|---|---|---|
| Install and imports | Clean environment command and result | Unknown |
| Geometry | Independent analytic fixtures, off-axis rays, crop/resize, reprojection | Unknown |
| Schema | Shape/dtype/range/units/mask validation and invalid-input tests | Unknown |
| Conversion | Determinism, duplicate handling, restart, errors and atomicity | Unknown |
| Hierarchy | Stable source IDs and logical hierarchy preservation | Unknown |
| Visualization | Actual executed UI/CLI workflows, alignment and screenshots where possible | Unknown |
| Curation | Selection persistence, override semantics and project isolation | Unknown |
| Aggregation | Reproducible manifests, independent mixtures, missing-source detection | Unknown |
| Security and privacy | Read-only inputs, safe paths and loading, no secret/data commits | Unknown |
| Performance | Recorded workload, environment, timings and memory | Unknown |
| CI | Workflow execution result or explicitly local-only verification | Unknown |

## Evidence record template
- Date, commit or diff, scope and environment:
- Command / workflow actually executed:
- Result (pass/fail/skipped/not run), counts if relevant:
- Independent oracle or source reference:
- Artifact path or reproducible fixture:
- Limitations and remaining risk:

## Review gates
Before marking a task complete, ensure requirements are satisfied, relevant tests actually ran, regressions are addressed, scientific assumptions are documented, unrelated user changes are preserved and limitations are stated. Report skipped checks separately. A failed gate returns the task to PLAN.md unless explicitly blocked. Never conflate a passing synthetic test suite with real-data validation.
