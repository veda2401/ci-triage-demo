from triage.agents import diagnose


def report():
    return {
        "run_url": "https://example.test/run", "limitations": [],
        "failed_jobs": [{"steps": [{"name": "pytest", "url": "log-url", "excerpt": [
            {"text": "AssertionError: -2 != 0"}]}]}],
        "pull_requests": [{"files": [{"path": "a.py", "url": "diff-url",
                                     "patch": "-return max(0, x)\n+return x"}]}],
    }


def test_unverifiable_citation_escalates():
    def infer(model, instruction, data, schema):
        if "ids" in schema["properties"]:
            return {"ids": list(data)}
        return {"cause": "Invented change", "citations": [
            {"id": "log-1", "quote": "invented text"},
            {"id": "diff-2", "quote": "+return x"}]}

    result = diagnose(report(), "fixture", infer)
    assert result["verdict"] == "escalated"
    assert "verified" in result["reason"]


def test_single_followup_budget():
    evidence = report()
    evidence["pull_requests"][0]["files"] *= 3

    def infer(model, instruction, data, schema):
        if "ids" in schema["properties"]:
            return {"ids": ["log-1", "diff-2"]}
        if "cause" in schema["properties"]:
            return {"cause": "Negative input is returned directly.", "citations": [
                {"id": "log-1", "quote": "-2 != 0"}, {"id": "diff-2", "quote": "+return x"}]}
        return {"decision": "lookup", "reason": "Check the next patch.",
                "lookup_id": data["available_lookup_ids"][0]}

    result = diagnose(evidence, "fixture", infer)
    assert result["verdict"] == "escalated"
    assert result["attempts"] == 2
    assert set(result["sources"]) == {"log-1", "diff-2", "diff-3"}
