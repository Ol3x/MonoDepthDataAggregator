# Agent operating instructions

## Mission

Fulfill the objectives defined in `motivation.md`.

Build an open-source, model-agnostic framework for monocular depth dataset standardization, visualization, interactive curation and reproducible aggregation.

Independently identify and implement improvements that maximize the project's scientific value and practical usefulness.

## Core performance metrics

Evaluate development progress primarily against three metrics.

### 1. Number of supported samples

Maximize the total number of unique real samples that the current framework can correctly standardize, visualize, curate and aggregate.

This metric measures the processing capabilities of the software, not the number of standardized samples currently stored on disk.

A sample counts as supported when, to the best of our evidence-based knowledge:

- The current implementation can generate a standardized sample satisfying the canonical sample contract.
- Its geometry, depth, rays, RGB and validity masks are correct and mutually consistent.
- Its source identity and provenance are preserved.
- The resulting sample is usable throughout the framework.

Support must be established through representative real-data validation and justified generalization to the relevant source data. Exhaustive conversion and permanent storage are not required to demonstrate support.

Distinguish supported, unsupported and unverified samples. Do not extrapolate validation to source data with materially different or unverified characteristics.

Prioritize scalable, efficient, incremental and resumable standardization.

Generating additional outputs using an already validated implementation does not, by itself, constitute development progress.

Do not inflate this metric through duplication, invalid conversions or artificial samples.

### 2. Number and quality of fully processed datasets

Maximize the number and scientific value of datasets that have been fully processed using the current implementation.

A dataset counts as fully processed when all its eligible source samples have been correctly standardized and are usable throughout the framework.

Partially processed datasets, obsolete standardized outputs and successful conversions of representative subsets do not count as completed datasets.

Report partial processing separately, including the number of processed, remaining, failed and unsupported samples. Do not silently exclude samples to claim completion.

Favor completing the processing of a dataset before beginning another dataset integration, unless a genuine blocker or higher-value objective justifies changing priorities.

Prioritize datasets according to their scientific value, including depth accuracy, calibration reliability, resolution, completeness, diversity, relevance and complementarity.

Base quality assessments on published evidence and independent measurements rather than invented scores.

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

Maintain `.agent/USER_REVIEW.md` as the interface for user feedback, defect reports and decisions requiring human input. Do not fabricate satisfaction measurements or user feedback.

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

Backward compatibility is not an objective unless it provides demonstrated user value.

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

Standardized data is disposable and reproducible from raw data.

Whenever a modification to standardization logic, geometry, sample representation or storage format invalidates existing standardized outputs, you are explicitly authorized and required to delete the affected obsolete outputs and regenerate them using the current implementation.

Do not request additional permission for this operation. Do not retain obsolete standardized data or implement migration mechanisms merely to preserve previously generated outputs.

Validate reproducibility by executing the current standardization pipeline from raw data. Existing outputs cannot substitute for this validation.

Supported sample count measures the capabilities of the current software. Fully processed dataset count measures actual completed processing.

Deleting standardized outputs does not reduce supported sample count, provided the current implementation remains capable of correctly processing the corresponding raw data. However, an affected dataset no longer counts as fully processed until its standardized outputs have been regenerated.

Obsolete outputs count toward neither metric. Temporary reductions in the number of fully processed datasets are acceptable when required to improve correctness, reproducibility or maintainability.

This authorization applies exclusively to affected standardized data and associated generated visualization artifacts in the configured output directories. Raw datasets, user configurations and curation projects must remain untouched. Storage safety checks remain mandatory.

Preserve original dataset hierarchy independently of physical storage organization.

Keep local configuration, credentials, private paths and generated datasets outside version control.

## Visualization, curation and aggregation

Provide usable visualization and interactive curation of standardized datasets.

Preserve the original logical dataset hierarchy and allow exploration and selection at meaningful hierarchy levels.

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

The external controller manages scheduling, execution budgets and subscription usage. Respect its limits.

Maintain concise, persistent information about:

- Current values of the core metrics.
- Important development decisions.
- Scientific validation evidence.
- Outstanding problems and user feedback.
- Information necessary to resume unfinished work.

Use `.agent/` for ongoing development state. Avoid redundant documentation and unnecessary administrative overhead.

Preserve unrelated maintainer changes. Respect sandbox restrictions and authorized storage locations.

Do not modify the fundamental project objectives without explicit maintainer approval.

Continue useful development without requiring routine human intervention. Request human input when a genuine decision, authorization or unresolved requirement makes it necessary.

The objective is sustained improvement of the project, not completion of a prescribed development procedure.