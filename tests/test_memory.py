"""Exercise PostgreSQL with real reports from two executions of one Git commit."""
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from triage import delivery, memory
from triage.comment import plain


def test_same_commit_history_and_feedback(tmp_path, monkeypatch):
    dsn = os.getenv("TRIAGE_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set TRIAGE_TEST_DATABASE_URL to a disposable PostgreSQL database")
    monkeypatch.setenv("TRIAGE_DATABASE_URL", dsn)
    repo = f"ci-test/{uuid.uuid4().hex}"
    shutil.copy(Path(__file__).resolve().parents[1] / "conftest.py", tmp_path)
    (tmp_path / "test_gate.py").write_text(
        "import os, pytest\n"
        "def test_gate():\n    assert os.environ['DEMO_GATE'] == 'open'\n"
        "@pytest.mark.skip\ndef test_skipped():\n    pass\n"
        "def test_always_passes():\n    pass\n", encoding="utf-8")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True).strip()

    git("init", "-q")
    git("add", "conftest.py", "test_gate.py")
    git("-c", "user.name=CI", "-c", "user.email=ci@example.test", "commit", "-qm", "fixture")
    sha = git("rev-parse", "HEAD")
    node = "test_gate.py::test_gate"
    run_url = f"https://github.com/{repo}/actions/runs/20"
    try:
        with memory.connect() as db:
            memory.initialize(db)
            for attempt, gate in [(1, "open"), (2, "closed")]:
                result = subprocess.run([sys.executable, "-m", "pytest", "-q", "--junitxml=result.xml"],
                                        cwd=tmp_path, env={**os.environ, "DEMO_GATE": gate,
                                        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}, capture_output=True)
                assert result.returncode == attempt - 1, result.stdout
                assert git("rev-parse", "HEAD") == sha
                assert not git("diff", "HEAD")
                xml = (tmp_path / "result.xml").read_bytes()
                for _ in range(2):  # Repeated delivery must preserve the observation count.
                    memory.save_report(db, repo, 20, attempt, sha, f"{run_url}/attempts/{attempt}", xml)
            memory.save_report(db, repo, 21, 1, sha, run_url, None)
            memory.save_report(db, repo, 22, 1, "different-sha", run_url, xml)
            h = memory.history(db, repo, sha, node)
            assert h["mixed"]
            assert [s["outcome"] for s in h["observations"]] == ["passed", "failure"]
            assert not memory.history(db, repo, "different-sha", node)["mixed"]
            assert not memory.history(db, repo, sha, "test_gate.py::test_skipped")["mixed"]
            assert not memory.history(db, repo, sha, "test_gate.py::test_always_passes")["mixed"]
            assert not memory.history(db, repo, sha, "unseen")["observations"]

        key = (repo, 20, 2)
        run = {"id": 20, "run_attempt": 2, "head_sha": sha, "pull_requests": [{"number": 1}],
               "event": "pull_request", "conclusion": "failure", "name": "Pricing tests"}
        event = {"action": "completed", "workflow_run": run, "repository": {"full_name": repo}}
        monkeypatch.setattr(delivery, "api", lambda path: run)
        monkeypatch.setattr(delivery, "investigate", lambda *args: {
            "attempt": 2, "head_sha": sha, "run_url": run_url})
        monkeypatch.setattr(delivery, "diagnose", lambda *args: pytest.fail("Expected memory handoff"))
        bodies = []

        def github(*args):
            if "--paginate" in args:
                return "[[]]"
            bodies.append(args[-1])
            return '{"html_url":"https://example.test/comment"}'

        monkeypatch.setattr(delivery, "github", github)
        assert "Posted escalated" in delivery.handle(repo, event)
        assert all(value in bodies[0] for value in [plain(node), "/attempts/1", "/attempts/2"])
        with memory.connect() as db:
            memory.feedback(db, key, "integration-test", "incorrect", "Initial rating")
            memory.feedback(db, key, "integration-test", "correct", "Both executions verified")
        with memory.connect() as db:
            assert db.execute("SELECT rating,note FROM triage_feedback WHERE repo=%s",
                              (repo,)).fetchall() == [("correct", "Both executions verified")]
            assert db.execute("SELECT diagnosis FROM triage_run WHERE repo=%s AND attempt=2",
                              (repo,)).fetchone()[0]["review"]["verdict"] == "escalated"
    finally:
        with memory.connect() as db:
            for table in ("triage_feedback", "triage_case", "triage_run"):
                db.execute(f"DELETE FROM {table} WHERE repo=%s", (repo,))

