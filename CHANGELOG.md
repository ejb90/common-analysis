# Changelog

## Unreleased

- Preserved integer and half-precision data through range selection and reductions. Means now accumulate exactly and round once to float64. Unsafe numerical conversions raise `NumericalError`. See [numerical precision](docs/concepts.md#numerical-precision).
- Added custom locations for the manifest, metadata and Parquet file. Forced replacement checks all three files before installing staged output.
- New runs use schema 1.2 with relative file references and a SHA-256 digest of the metadata. Readers still accept 1.0 and 1.1. Rewrite older custom runs to fresh paths before using forced replacement.
- Rejected directories and symbolic links in place of run files. Opening a run reads exactly one Parquet file.
- Added public error classes, shared history validation and an [examples cookbook](docs/examples/cookbook.md).
- Included the inspection command and Rich Click in the base installation. Lowered the supported Python minimum to 3.12.
- Adopted the [MIT licence](LICENSE.md).
