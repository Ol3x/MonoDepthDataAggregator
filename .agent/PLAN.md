# Living development plan

Status as of 2026-11-30. The baseline repository and configured storage were inspected. See QUALITY.md for executed checks and PROGRESS.md for the resume checkpoint.

| Priority | Task | Exit evidence | Status |
|---|---|---|---|
| P0 | Repository and environment audit | Inventory modules, imports, existing scripts, tests, packaging, licenses, available data and workflows; preserve user changes | Initial audit recorded |
| P0 | Establish baseline | Reproducible test command, synthetic fixtures, baseline results and clean-install path; record failures | Storage regression harness verified. Packaging and conversion baseline pending |
| P0 | Specify canonical geometry and data contract | Written conventions, source-backed decisions and independent analytic tests | v1 draft and scalar pinhole tests cover crop and resize calibration. Array validation, resampling and serialization pending |
| P0 | Validate NYUv2 reference behavior | Primary-source audit, synthetic HDF5 tests, real-data check if authorized and available | Projection audit and bounded real depth-field comparison complete. Labeled depth frame and pixel origin unresolved |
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
The [v1 sample draft](../docs/sample-contract-v1.md) and tested scalar geometry establish a reference for rectified pinhole adapters, including crop and half-pixel resize calibration. Next implement executable array and mask validation on synthetic samples and cross-check it against the reference. This requires a verified array environment. Before enabling any writer, validate mount identity, space, permissions and overlap at execution time.

## Blockers / decisions
The NYU reference script requires unavailable `h5py`, `numpy` and the external projective geometry helper. The toolbox projects points into the RGB frame while storing depth-camera scalar values, and the labeled file's exact preparation path remains open. The toolbox also uses different pixel origins in its back-projection and rectification routines. Inspect independent labeled-release evidence before connecting a metric NYU writer. Legacy writers still reference the former `data_processing` namespace and configuration names. See USER_REVIEW.md for local storage availability and the RDR2 blocker.
