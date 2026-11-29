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

## AI-assisted development

This project will be developed extensively using AI coding agents. A significant portion of its implementation, documentation and tests may be agent-generated.

Users and contributors should be aware of this development approach. Particular attention should be paid to the correctness of dataset-specific conventions, geometric transformations and preprocessing operations, which require careful validation.
