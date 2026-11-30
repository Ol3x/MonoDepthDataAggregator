# Development goals and acceptance gates

Authority: `motivation.md` and `AGENTS.md`. These goals operationalize the vision; the implementation is deliberately open. Maintain measurable evidence in QUALITY.md. Do not interpret unchecked goals as proof of existing defects.

## G1 — Canonical data contract and dataset integration
- [ ] Document a versioned sample schema and all geometric conventions, validity semantics, metadata and source hierarchy mapping. Provide executable validation and analytic geometry tests.
- [ ] Provide a reusable adapter interface and a documented path for adding datasets without changing curation or aggregation logic.
- [ ] Audit NYUv2 against primary sources and the reference scripts; support a reproducible conversion with synthetic HDF5 fixtures and opt-in real-data validation.
- [ ] Audit other existing adapters and report each as unverified, synthetic-tested or real-data-validated, with evidence. Add new datasets only when conventions and lawful access can be established.
- [ ] Demonstrate stable IDs, traceability, deterministic conversion, interruption recovery, error reporting and schema compatibility.

## G2 — Visualization
- [ ] Render aligned RGB, depth, validity and point clouds from standardized samples. Document units, scales, invalid-value rendering and camera coordinates.
- [ ] Verify reconstruction and alignment with analytic fixtures; use representative real samples when available.
- [ ] Provide a runnable documented example with no private data. Exercise UI interactions and record screenshots/logs where supported.

## G3 — Interactive curation
- [ ] Browse original logical hierarchy without requiring physical standardized storage to mirror it. Support datasets, available intermediate levels, and individual samples.
- [ ] Define and test selection semantics (including ancestor/descendant overrides, empty selections and persistence). Keep selections scoped to independent projects.
- [ ] Test large or paginated hierarchies, loading/error states, missing data and practical navigation latency. Establish benchmark baselines before declaring targets.

## G4 — Reproducible aggregation
- [ ] Define versioned, serializable configuration for source datasets, selections, filters and transforms; document their order and precedence.
- [ ] Demonstrate two independent projects using identical standardized inputs but producing different mixtures without modifying inputs or each other.
- [ ] Generate a deterministic manifest/export with stable identifiers, source versions, configuration and reproducibility metadata. Test reruns, missing inputs, invalid configuration and ordering.
- [ ] Provide a small end-to-end example from conversion through curation to aggregation.

## G5 — Open-source readiness
- [ ] Clean installation, documented public interfaces, examples, contributor guidance and dataset license/attribution notes.
- [ ] CI runs synthetic tests, lint and other justified checks on documented supported environments; no private data required.
- [ ] Document benchmark methodology, known limitations and validation status per dataset. No release-ready claim with unresolved critical scientific correctness defects.

## Prioritization
Scientific correctness and protection of user data precede new features. Then favor vertical slices that connect the four user-facing objectives, regression prevention and reproducibility, followed by measured usability/performance improvements. Do not optimize for test counts, lines of code, number of adapters or activity alone. Targets may be refined with evidence; do not silently lower acceptance gates.
