import json

from triage import delivery


def test_same_workflow_run_delivery_twice(monkeypatch):
    run = {"name": "Pricing tests", "id": 123, "event": "pull_request", "conclusion": "failure",
           "head_sha": "abc", "run_attempt": 2, "pull_requests": [{"number": 1}]}
    event = {"action": "completed", "repository": {"full_name": "owner/demo"}, "workflow_run": run}
    comments = []
    monkeypatch.setattr(delivery, "api", lambda path: run)
    monkeypatch.setattr(delivery, "investigate", lambda *args: {"attempt": 2, "head_sha": "abc"})
    monkeypatch.setattr(delivery, "diagnose", lambda *args: {"verdict": "accepted"})
    monkeypatch.setattr(delivery, "format_comment", lambda *args: "Reviewed diagnosis")

    def github(*args):
        if "--paginate" in args:
            return json.dumps([comments])
        assert args[:3] == ("api", "-X", "POST")
        comments.append({"id": 17, "user": {"login": "github-actions[bot]"},
                         "body": args[-1].removeprefix("body=")})
        return json.dumps({"html_url": "https://github.com/owner/demo/pull/1#issuecomment-17"})

    monkeypatch.setattr(delivery, "github", github)
    assert "Posted accepted" in delivery.handle("owner/demo", event)
    assert "Already posted comment 17" in delivery.handle("owner/demo", event)
    assert len(comments) == 1
