# Hydrocode analysis framework

Read docs/design.md and docs/roadmap.md before project work. START_HERE.md contains the initial task only. Follow the current user request for subsequent work.

- Optimise for material histories, about 90% of the workload. Preserve the ability to add other coordinate structures.
- Keep parsing, normalisation, storage, analysis and downstream exports separable. qa_tool consumes published files. Keep it out of runtime dependencies and leave its repository unchanged.
- Preserve units, missingness, coordinate identity and precision. Reject ambiguous merges. Never silently interpolate, discard duplicate times, or expand sparse data into a dense product.
- Use synthetic fixtures in version control. Keep private parsers and actual simulation outputs external unless explicitly authorised.
- Use a small documented Python API, typed interfaces and tests. Prefer existing scientific libraries. Record the commands run and distinguish synthetic coverage from validation against actual outputs.
- Update the roadmap as work lands. Keep proposals distinct from confirmed requirements. Avoid scaffolding future backends before they are needed.
