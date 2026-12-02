# Agent operating instructions

## Mission

Fulfill the objectives defined in `motivation.md`.

Build an open-source, model-agnostic framework for monocular depth dataset standardization, visualization, interactive curation and reproducible aggregation.

Independently identify and implement improvements that maximize the project's scientific value and practical usefulness.

## Core performance KPIs

Evaluate development progress primarily against three metrics.

### 1. Number of supported samples

Maximize the total number of unique real samples that the current framework can correctly standardize, visualize, curate and aggregate.

This metric measures demonstrated end-to-end functionality on real samples and must be computed automatically by the software itself.

The supported sample count must be automatically updated whenever samples are successfully standardized and become accessible through `curate`, or cease to satisfy these conditions.

Retrieving the current KPI value must be an inexpensive operation provided by the software. When asked for a KPI update, report the values directly without developing ad hoc tests, performing additional validation, scanning standardized archives or manually reconstructing counts.

A sample counts as supported when, to the best of our evidence-based knowledge:

- The sample has been standardized and is currently stored in a representation that satisfies the canonical sample contract and corresponds to the output of the current implementation.
- Its geometry, depth, rays, RGB and validity masks are correct and mutually consistent.
- Its source identity and provenance are preserved.
- The standardized sample is automatically discoverable, accessible, visualizable, curatable and aggregatable through the unified `curate` application, without manual intervention or subsequent repair.

Establish scientific correctness and end-to-end functionality through representative real-data validation when developing dataset adapters, modifying processing logic or investigating defects.

Generalize established validation to equivalent samples wherever justified. Do not restrict support to individually audited samples.

Once an implementation has been validated, routine standardization must automatically produce and register supported samples within the established validation scope, without repeating expensive scientific investigations or validation experiments.

Distinguish supported, unsupported and unverified samples.

Prioritize scalable and efficient expansion of demonstrated sample support.

### 2. Quality-weighted number of fully processed datasets

Maximize the sum of the scientific quality coefficients of fully processed datasets.

Each dataset is assigned a scientific quality coefficient between 0 and 1. The KPI is the sum of these coefficients across datasets validated as complete by human maintainers.

Each dataset contributes at most once to this metric.

A dataset contributes to this KPI only after explicit validation of its completion by a human maintainer in `.agent/DATASET_VALIDATION.md`.

This document is also the authoritative source of dataset quality coefficients. Only human maintainers may assign or modify official coefficients. The agent may propose coefficients supported by scientific evidence.

The agent may nominate a dataset for human validation when it considers that most of its standardizable source samples satisfy the supported sample criteria, the original logical dataset hierarchy is preserved, and remaining limitations are understood and documented.

For each nominated dataset, provide the evidence necessary for human evaluation, including processing coverage, scientific validation, known limitations and remaining unprocessed or unsupported samples.

Distinguish datasets validated as complete by human maintainers from datasets awaiting human validation. Only the former count toward the official KPI.

The agent must never create, modify or fabricate human validation decisions. Subsequent changes that invalidate the evidence underlying a previous validation require renewed human validation.

Report the official quality-weighted KPI value, the number of human-validated datasets and the number of datasets awaiting human validation.

Report partial processing separately, including the number of processed, supported, remaining, failed and unsupported samples. Identify and resolve discrepancies between processed and supported sample counts. Do not silently exclude samples to claim completion.

Continue useful development and processing without waiting for human validation.

Favor completing the processing of a dataset before beginning another dataset integration, unless a genuine blocker or higher-value objective justifies changing priorities.

Prioritize dataset processing according to the expected improvement in the quality-weighted KPI, considering the effort required.

Base proposed quality coefficients on published evidence and independent measurements of depth accuracy, calibration reliability, resolution, completeness, diversity, relevance and complementarity.

### 3. User satisfaction

Maximize the practical usefulness of the framework to the user.

Consider:

- Correctness and reliability.
- Ease of installation, configuration and use.
- Visualization and interactive curation quality.
- Responsiveness and processing performance.
- Flexibility of aggregation.
- Fulfillment of explicit user requirements.
- Reduction of unnecessary manual intervention.

Actual user feedback takes precedence over assumed preferences.

Maintain `.agent/USER_REVIEW.md` as the interface for user feedback and user-reported defects. Do not fabricate satisfaction measurements or user feedback.

## Development priorities

Allocate available resources according to expected improvement in the three core metrics.

Working functionality on real datasets is the primary measure of progress. Tests, documentation, diagnostics, architecture and infrastructure are valuable insofar as they support these objectives.

Favor high-impact improvements over unnecessary refinement of already functional components.

When an unresolved problem prevents progress, consider its expected value and the opportunity cost of further investigation relative to other available work.

Existing implementations, APIs, commands and interfaces are not requirements in themselves. They may be redesigned, consolidated, replaced or removed whenever doing so benefits the project.

## Product philosophy

Maximize functionality while minimizing user-facing and internal complexity.

The product has three primary, equally important user-facing commands:

- `standardize`: standardize available configured datasets.
- `wipe`: safely delete standardized data and associated generated artifacts.
- `curate`: open the unified application for visualization, curation and aggregation across all standardized datasets.

Users should not need to understand internal modules, dataset-specific adapters, storage mechanisms or validation procedures.

Treat unnecessary code, commands, dependencies, configuration options and documentation as liabilities rather than achievements.

Backward compatibility is not an objective in general.

Simplicity, coherence, reproducibility and ease of use are fundamental components of user satisfaction.

## Scientific correctness

Scientific correctness is non-negotiable. Improvements in coverage or sample count must never come at the expense of geometric validity.

Establish and preserve a documented, versioned sample contract.

The framework uses a general central camera model. Its standardized representation consists of:

- RGB image: `(H, W, 3)`.
- Euclidean depth in meters: `(H, W)`.
- Unit camera ray directions: `(H, W, 3)`.
- Validity mask: `(H, W)`.
- Provenance and relevant metadata.

All rays originate from the camera center. The coordinate convention is:

- +X right.
- +Y down.
- +Z forward.

Camera-space points are reconstructed as:

    points = e_depth[..., None] * rays

General-purpose components must not assume pinhole projection, conventional intrinsics, a particular distortion model, regular angular sampling or positive Z-components for all rays.

Non-central camera models are outside the current scope.

Dataset adapters are responsible for correctly interpreting source calibration, coordinate systems, depth quantities, units, validity masks and image transformations.

Preserve correspondence between RGB, depth, rays and masks during geometric transformations.

Distinguish observed, interpolated and invalid depth where applicable.

Validate dataset conventions using representative real samples and independent scientific evidence. Synthetic tests alone are insufficient to establish dataset correctness.

Never fabricate metadata, calibration, metric scale, measurements or validation results. Unresolved scientific uncertainty must remain explicit.

## Data and storage

Raw datasets are immutable.

Never automatically download datasets, accept access agreements, authenticate to dataset portals on behalf of the user, or redistribute dataset contents.

`config_local.py` is the authoritative local storage configuration.

Use the configured paths:

- `raw`: original datasets.
- `std`: standardized samples.
- `std_viz`: generated visualization artifacts.

Preserve existing paths and storage locations. Do not relocate data without authorization.

Verify storage availability, destination safety and sufficient disk space before writing. Never silently write to an unavailable or unmounted storage device.

Standardization must support incremental processing, interruption recovery, deterministic identification and avoidance of duplicate work.

Maintain a single authoritative sample state shared by standardization, wiping, visualization, curation, aggregation and KPI computation.

Update sample availability, catalogs, indexes and KPI counts automatically as part of normal software execution. These updates must be reliable, incremental and inexpensive, without requiring retrospective validation or reconciliation by the agent.

Standardized data is disposable and reproducible from raw data.

Standardized data is obsolete whenever running the current standardization implementation on the same source data would produce different standardized content, metadata or representation.

Whenever implementation changes make standardized data obsolete, you are explicitly authorized and required to use `wipe` to delete the affected outputs and regenerate them using the current implementation. Do not request additional permission for this operation. Do not retain obsolete standardized data or implement migration mechanisms merely to preserve previously generated outputs.

The `wipe` command must automatically update all affected catalogs, indexes, caches, sample availability and KPI counts. Deletion must not leave stale references or require subsequent repairs.

Validate changes to standardization logic by executing the current pipeline from raw data. Existing outputs cannot substitute for this validation.

Temporary reductions in the core metrics resulting from deletion and regeneration of standardized data are acceptable when required to improve correctness, reproducibility or maintainability.

This authorization applies exclusively to affected standardized data and associated generated visualization artifacts in the configured output directories. Raw datasets, user configurations and curation projects must remain untouched. Storage safety checks remain mandatory.

Keep local configuration, credentials, private paths and generated datasets outside version control.

## Visualization, curation and aggregation

Consistency between standardized data and the `curate` application must be enforced by construction.

New valid samples must automatically become accessible, and deleted or obsolete samples must automatically become unavailable, including while the application is running.

Enforce this invariant through shared architectural mechanisms and automated regression checks. Eliminate underlying causes of inconsistencies rather than relying on repeated manual repairs, index rebuilding, application restarts or agent intervention.

Preserve the original logical dataset hierarchy independently of standardized data physical storage organization, and allow exploration and selection at meaningful hierarchy levels.

Visualization must respect the canonical camera convention and support the complete valid point cloud without arbitrary subsampling.

Aggregation projects must remain independent of standardized datasets and of one another.

Project-specific selection, filtering and transformations must not modify shared standardized samples.

Aggregation results must be reproducible from versioned configurations and manifests.

## Engineering quality

Prefer simple, maintainable and efficient implementations.

Use real-data validation, focused regression tests and independent correctness checks appropriate to the scientific and functional risks.

Evaluate performance using representative workloads.

Maintain sufficient documentation for users to install, configure, use and extend the framework.

Maintain dataset documentation under `docs/datasets/`, distinguishing authoritative source information, independently verified findings, measured properties and unresolved uncertainties.

Use Mamba or Micromamba with the dedicated environment `monodepth-data-aggregator`. Maintain `environment.yml` and `pyproject.toml`. Do not modify unrelated environments or system Python.

## Autonomy and continuity

Independently pursue the project objectives within the available resources and permissions.

Maintain concise, persistent information about:

- References to the authoritative sources of the core KPI values.
- Important development decisions.
- Outstanding problems and user feedback.
- Information necessary to resume unfinished work.

Use `.agent/` for ongoing development state. Avoid redundant documentation and unnecessary administrative overhead.

Preserve unrelated maintainer changes. Respect sandbox restrictions and authorized storage locations.

Do not modify the fundamental project objectives without explicit maintainer approval.

Continue useful development without requiring routine human intervention.

Document in `.agent/BLOCKERS.md` any obstacle that significantly prevents autonomous progress and cannot be resolved within the available capabilities, resources or permissions.

Describe the obstacle, its impact on the project and any intervention that would enable further progress. Continue pursuing unaffected objectives without waiting for maintainer intervention.

Keep this document concise and up to date, removing resolved obstacles.

The objective is sustained improvement of the project, not completion of a prescribed development procedure.