# Motivation

Monocular depth estimation research increasingly relies on training on mixtures of datasets. Building such mixtures is challenging: datasets follow different conventions, formats and directory structures, and often require dataset-specific preprocessing.

Although many monocular depth models are open source, their data preparation pipelines are often not published. Similarly, existing large-scale aggregated datasets do not always provide their preprocessing, filtering or selection logic. This limits reproducibility and leads to duplicated engineering efforts.

## Objectives

This project aims to provide an open-source, model-agnostic framework for:

- **Standardization:** converting individual datasets into a unified format through reproducible, dataset-specific pipelines.
- **Visualization:** providing common visualization tools to inspect standardized data, including RGB images, depth maps and point clouds.
- **Interactive curation:** enabling fast exploration of the original dataset file hierarchy, using standardized data for visualization. Users should be able to inspect and select data at any level, from entire datasets to individual scenes or samples.
- **Aggregation:** creating reproducible dataset mixtures with independent selection, filtering and preprocessing configurations.

## One framework, multiple aggregation projects

A core principle is to decouple dataset integration from dataset curation.

Once integrated, a dataset becomes a reusable resource across multiple independent aggregation projects. Each project can define its own selection criteria without affecting the underlying datasets or other projects.

For example, one project may exclude scenes containing flying pixels, while another may retain them to maximize training data diversity. Similarly, one project may favor datasets where depth maps represent the surfaces of transparent objects, such as glass, while another may favor datasets where depth values correspond to the objects visible behind them.

The goal is not to build another fixed dataset, but to provide shared infrastructure for constructing, inspecting and reproducing custom dataset mixtures.

## Dataset acquisition, documentation and characterization

Dataset acquisition is intentionally not automated by this framework. Many datasets require authentication, access requests, license acceptance, consent forms or agreements regarding permitted usage.

Instead, the project aims to provide comprehensive, reproducible documentation for manually acquiring, understanding and evaluating each dataset.

Dataset documentation should cover:

- **Acquisition:** official sources, download instructions, access requirements, licensing and usage restrictions.
- **Acquisition history:** dates of successful manual downloads, dataset versions and changes in availability.
- **File organization:** original directory hierarchy, file formats, metadata and expected contents.
- **Acquisition methodology:** sensors, reconstruction techniques, synthetic rendering methods and depth-generation processes.
- **Quality characterization:** depth accuracy, completeness, noise, flying pixels, boundary artifacts, transparent and reflective materials, and RGB-depth alignment.
- **Diversity:** environments, objects, materials, lighting conditions, viewpoints and scene composition.
- **Validity domain:** reliable depth ranges, environmental conditions, sensor limitations and situations in which depth measurements become unreliable.

This documentation should help researchers make informed decisions when constructing dataset mixtures, without imposing universal dataset selection or filtering criteria.

## Storage and portability

The framework must support large-scale datasets distributed across multiple storage devices, including internal disks, external SSDs, HDDs and mounted storage volumes.

Each dataset should have independently configurable storage locations for:

- **Raw data:** manually acquired original dataset files, preserved without modification.
- **Standardized data:** samples converted into the framework's common representation.
- **Visualization artifacts:** optional generated previews and other derived visualization resources.

Aggregation projects should have independent storage locations and configurations, without unnecessarily duplicating standardized datasets.

The framework must remain portable across machines and users. Machine-specific storage configurations must be separated from version-controlled source code.

Storage organization should account for scalability, filesystem limitations, efficient exploration, interrupted processing and reproducibility.

## AI-assisted development

This project will be developed extensively using AI coding agents. A significant portion of its implementation, documentation and tests may be agent-generated.

Users and contributors should be aware of this development approach. Particular attention should be paid to the correctness of dataset-specific conventions, geometric transformations and preprocessing operations, which require careful validation.

## Local dataset discovery and processing

Users acquire datasets manually and specify their raw, standardized and visualization storage locations through a local configuration. The framework discovers available data by inspecting the configured raw locations and performs standardization and visualization using the corresponding user-selected destinations. Missing datasets or unavailable storage are reported explicitly, without automatic downloads or silent fallback locations. Raw data is preserved unchanged, and storage devices may be distributed across multiple disks.
