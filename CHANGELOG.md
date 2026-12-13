# Changelog

## Unreleased

- Added [ALE connectivity](docs/examples/ale.md), labelled histories, reader composition and problem-specific TOML overrides. Format 1.4 stores an integrity-checked entity catalogue. Ordinary material and time histories still write 1.3.
- UCNS3D preserves the IDs from the companion reduction. Move any custom material names out of the reader schema and into a separate overrides file.

- Added a [UCNS3D reader example](docs/examples/ucns3d.md) with a TOML input schema, restart handling and terminal and HTML previews.
- Preserved integer and half-precision data through range selection and reductions. Means now accumulate exactly and round once to float64. Unsafe numerical conversions raise `NumericalError`. See [numerical precision](docs/concepts.md#numerical-precision).
- Added custom locations for the manifest, metadata and Parquet files. Forced replacement checks every file before installing staged output.
- Schema 1.3 stores multiple named histories with verified coordinate summaries. Use `read_manifest` for a preview and `open` for validation. See [multiple histories](docs/examples/runnable.md#multiple-histories-and-discovery).
- Schema 1.2 introduced file binding with relative file references and a SHA-256 digest of the metadata. Readers still accept 1.0 and 1.1. Rewrite older custom runs to fresh paths before using forced replacement.
- Rejected directories and symbolic links in place of run files. Opening a run reads exactly one Parquet file per dataset.
- Added public error classes, shared history validation and an [examples cookbook](docs/examples/cookbook.md).
- Included the inspection command and Rich Click in the base installation. Lowered the supported Python minimum to 3.12.
- Adopted the [MIT licence](LICENSE.md).
