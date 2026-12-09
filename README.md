# MonoDepthDataAggregator

MonoDepthDataAggregator helps researchers build reproducible mixtures of monocular depth data. It turns locally acquired datasets into a shared representation, lets you inspect and curate them together, and keeps each aggregation project independent of the source data.

The framework does not download datasets. You acquire data under each dataset's own access and license terms, then point the project at those local files.

UnrealStereo4K-Q is supported as aligned RGB plus pixel-disparity targets.
Because its quarter-resolution release omits camera calibration, these samples
are browseable in `curate` but do not claim metric depth or point clouds. See
`docs/datasets/unrealstereo4k.md`.

## Get started

Create the project's environment and install it from this checkout:

```bash
mamba env create --file environment.yml
mamba run -n monodepth-data-aggregator python -m pip install --no-build-isolation --no-deps .
```

Micromamba users can substitute `micromamba` for `mamba`.

Copy [`config_local.example.py`](config_local.example.py) to `config_local.py`. Set absolute local paths for each dataset's `raw`, `std` and `std_viz` directories. Raw directories hold your original data; the other two hold generated project data. Keep this local file and its machine-specific paths out of version control. The framework will report datasets that are missing or not yet supported; it will not download data or write to a fallback location.

## Use the project

Run commands from the repository with the project environment active, or prefix them with `mamba run -n monodepth-data-aggregator`.

The primary user commands are `standardize`, `wipe` and `curate`. In a source checkout, invoke them as `python -m standardize`, `python -m wipe` and `python -m curate`. `python -m curate --status` reads incremental sample state maintained by standardization and wiping without walking raw trees or opening standardized archives. Every successfully published sample is standardized-supported by construction; each source identity is in exactly one state: standardized-supported, failed, or unprocessed. The catalog fingerprints the processing implementation and source identity inventory, so obsolete outputs are removed and regenerated on the next `standardize` run.

### Standardize

```bash
python -m standardize
```

This processes available configured datasets with supported integrations. It can be rerun after interruption and skips samples already standardized. Raw data stays unchanged. Storage checks run before output is written, and unavailable or unsafe destinations are reported.

Use `python -m standardize --dataset structured3D --limit 10` to select one configured dataset and cap the number of source samples processed. Repeat `--dataset` to select multiple datasets.

The currently integrated datasets and their scope are listed in the [dataset notes](docs/datasets/), including TartanAir V1, UrbanSyn and Virtual KITTI 2. Dataset availability depends on your local files and the specific release. Unsupported or scientifically unresolved formats are reported rather than converted using guessed geometry or scale.

### Wipe generated standardized data

```bash
python -m wipe
```

This deletes generated data inside configured `std` and `std_viz` directories so it can be rebuilt with `standardize`. It retains only the small standardized sample-state catalog needed to report remaining source work inexpensively. It preserves raw datasets and curation projects. The command checks destination safety before deleting anything and reports configured output volumes that are unavailable.

Use `python -m wipe --dataset structured3D` to wipe one configured dataset, or repeat `--dataset` to select several.

### Curate and aggregate

```bash
python -m curate
```

This opens the unified desktop application for browsing standardized datasets, reviewing images, depth and 3D geometry, and selecting data across the original dataset hierarchy. Selection and aggregation settings belong to a project, so you can create different mixtures without changing shared standardized samples.

## What the shared representation means

Each standardized sample contains an RGB image, metric Euclidean depth, a camera ray for every pixel, a geometry-validity mask, and source provenance. The documented, versioned [sample contract](docs/sample-contract-v2.md) defines the coordinate convention and how to reconstruct camera-space points. Dataset-specific calibration and depth semantics are handled during standardization.

## Dataset information

See [`docs/datasets/`](docs/datasets/) for acquisition references, release coverage, validation evidence and known uncertainties. Acquisition remains manual because access terms vary by dataset. Keep the original data in place and configure its path locally.

## For contributors

The project's objectives and agent operating guidance are in [`AGENTS.md`](AGENTS.md). Additional contributor workflows are documented in [`docs/development/README-legacy-workflows.md`](docs/development/README-legacy-workflows.md); dataset-specific scientific evidence belongs in `docs/datasets/`.
UnrealStereo4K-Q is supported as aligned RGB plus pixel-disparity targets.
Because the quarter-resolution release omits camera calibration, these samples
are browseable in `curate` but do not claim metric depth or point clouds. See
`docs/datasets/unrealstereo4k.md`.
