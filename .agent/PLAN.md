# Living development plan

Status: initial plan; repository contents beyond the supplied example have not been inspected. This is a proposed sequence, not a report of completed work. Update after each iteration, linking to goals and evidence. Maintain a small prioritized backlog and explicit blockers here rather than duplicating multiple planning files.

| Priority | Task | Exit evidence | Status |
|---|---|---|---|
| P0 | Repository and environment audit | Inventory modules, imports, existing scripts, tests, packaging, licenses, available data and workflows; preserve user changes | Pending |
| P0 | Establish baseline | Reproducible test command, synthetic fixtures, baseline results and clean-install path; record failures | Pending |
| P0 | Specify canonical geometry and data contract | Written conventions, source-backed decisions and independent analytic tests | Pending |
| P0 | Validate NYUv2 reference behavior | Primary-source audit, synthetic HDF5 tests, real-data check if authorized and available | Pending |
| P0 | Reliable conversion and indexing | Stable source IDs, hierarchy mapping, crash/retry tests, no input mutation | Pending |
| P1 | First complete vertical slice | Convert fixture, visualize, select, aggregate, reproduce manifest | Pending |
| P1 | Interactive curation | Executed UI tests, independent project isolation, hierarchy and selection semantics | Pending |
| P1 | Audit remaining existing adapters | Per-dataset evidence and validation status | Pending |
| P1 | Public documentation and CI | Clean environment install, examples, documented limitations and passing checks | Pending |
| P2 | Measure and improve scaling | Reproducible benchmarks and justified improvements | Pending |

## Initial NYUv2 investigation leads (not confirmed defects)
- Verify HDF5 axis ordering, RGB normalization, depth units, official calibration values, crop convention and meaning of rawDepths versus depths. Confirm the helper functions' ray and point definitions.
- Test off-axis Z-to-range conversion independently and verify cropped rays correspond to the same original pixels as depth, RGB and validity masks.
- Investigate whether separate output-file and processed-log writes can become inconsistent on interruption; test recovery. Check index-capacity exhaustion at the final write and ensure a committed sample cannot be reported as failed.
- Check whether failed samples are permanently skipped, whether the next-index scan tolerates partial/corrupt directories, and whether source identifiers preserve original hierarchy when relevant metadata is available.
- Check import dependencies outside the repository and whether an external projective_geometry module prevents standalone installation.

## Active iteration
Not started. On first run replace this section with the selected task, hypothesis, planned verification and budget. At the end, record evidence, remaining risks and next task in PROGRESS.md.

## Blockers / decisions
No repository audit has been performed. Real dataset access, tooling, compute limits, current Git branch and existing UI stack are unknown. Discover locally. Do not infer access permission from a configured path alone.
