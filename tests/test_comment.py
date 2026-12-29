from triage.comment import format_comment


def test_accepted_comment_links_only_cited_sources():
    url = "https://github.com/demo/repo/actions/runs/1"
    report = {"run_url": url, "verdict": "accepted",
              "proposal": {"cause": "Boundary check removed.", "citations": [
                  {"id": "log-1", "quote": "assert -1 == 0"}]},
              "sources": {"log-1": url, "diff-2": "unused"}}
    body = format_comment(report, "Run the boundary test.")
    assert "Likely cause" in body and url in body and "assert -1 == 0" in body
    assert "unused" not in body and "Run the boundary test." in body


def test_escalation_omits_unverified_proposal():
    report = {"run_url": "https://github.com/demo/repo/actions/runs/1",
              "verdict": "escalated", "reason": "Missing logs",
              "proposal": {"cause": "Unverified explanation"}}
    body = format_comment(report, "Inspect the runner log.")
    assert "Missing logs" in body and "Unverified explanation" not in body
