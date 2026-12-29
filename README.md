# CI triage demo

Run the evidence collector from the repository root with Python 3.10+ and an authenticated GitHub CLI (`gh`) on PATH.

```console
python -m triage investigate veda2401/ci-triage-demo 52502634668 --output evidence.json
```

Omit `--output` to print the report. The collector reads the latest attempt of the supplied run and includes failed jobs, step excerpts, and changed files from the base and head revisions associated with the run. Inspect `limitations` for missing log or patch evidence. Pull requests without a recorded association are not inferred from branch names. Collection requires access to the repository and its Actions logs.

## Investigator and evidence reviewer

Start Ollama locally, install the model once, then collect and review a run:

```console
ollama pull qwen2.5:1.5b
python -m pip install -r requirements-agents.txt
python -m triage investigate veda2401/ci-triage-demo 52502634668 --output evidence.json
python -m triage.agents evidence.json --output diagnosis.json
```

The investigator selects evidence by ID and proposes a code-change diagnosis. The reviewer checks quoted text against the snapshot, then independently judges whether the cited log and diff support the explanation. It can request one additional source before escalation. Only an accepted verdict represents a reviewed diagnosis. Escalated proposals are unverified. Both roles use the local Ollama model; neither can modify the repository. Use `--model` to select another installed model with structured output support.

## Format a reviewed PR comment

Pass the diagnosis JSON and a concrete next check to render GitHub Markdown:

```console
python -m triage.comment diagnosis.json --next-check "Restore the zero-price guard locally and rerun the pricing tests." --output comment.md
```

Accepted reviews include the likely cause and linked quotations. Escalated reviews show the missing evidence and the requested human check.
