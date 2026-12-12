# common-analysis

Part of the Common Tools suite, alongside `common-models` and `common-qa`.
The projects are independent; a direct analysis-to-QA integration is not yet
provided. The distribution is named `common-analysis` and its Python
import is `common_analysis`.

`common_analysis` is the Python package for normalising simulation results and working with labelled material histories. Supply a parser and an adapter, select a quantity, and save a self-describing Parquet run that can be reopened without the original parser.

[Get started](quickstart.md){ .md-button .md-button--primary }
[Connect a reader](guides/readers.md){ .md-button }

## Current scope

A run holds one material history or one time-only series. The [runnable scripts](examples/runnable.md) demonstrate validated schemas, unit conversion, selections and processing. It writes and reopens Parquet directories. The examples use synthetic data; real simulation files and parser parity have not yet been validated. See [concepts](concepts.md) for the data contract and [other data structures](examples/structures.md) for designs that are not yet supported.

The repository contains the planning documents in `hydro-analysis/docs/design.md` and `hydro-analysis/docs/roadmap.md`.
