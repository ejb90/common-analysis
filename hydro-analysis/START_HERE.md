# First Codex task

Read AGENTS.md, docs/design.md and docs/roadmap.md. Inspect the working tree first. Implement the first end-to-end material-history example from milestones 0 and 1. Preserve existing files and conventions.

If starting from an empty project, use a src layout, pyproject.toml, uv, pytest and Ruff. Use hydro as a provisional import name. Start with a callable returning synthetic nested dictionaries and a separate mapping adapter. If an actual parser is supplied, inspect its return shape first and document differences. Do not guess proprietary formats or block on missing samples.

Make a runnable example that reads the synthetic output, selects one material and quantity, writes the run to Parquet, reopens it and reproduces the same selection. Include the manifest, simulation metadata, validation and tests listed in milestone 1. Document how to substitute a real parser. Run tests and lint, then report the API, commands, results and unresolved assumptions.

Stop after this slice. Defer the QA exporter, extensive analysis API, optimised readers and additional formats. Do not publish, push or change qa_tool.
