# CI triage demo

Run the evidence collector from the repository root with Python 3.10+ and an authenticated GitHub CLI (`gh`) on PATH.

```console
python -m triage investigate veda2401/ci-triage-demo 52502634668 --output evidence.json
```

Omit `--output` to print the report. The collector reads the latest attempt of the supplied run and includes failed jobs, step excerpts, and changed files from the base and head revisions associated with the run. Inspect `limitations` for missing log or patch evidence. Pull requests without a recorded association are not inferred from branch names. Collection requires access to the repository and its Actions logs.
