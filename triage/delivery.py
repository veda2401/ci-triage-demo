"""Handle a GitHub Actions workflow_run delivery using a scoped job token."""
import json
import os
from pathlib import Path

from triage.__main__ import api, github, investigate
from triage.agents import diagnose
from triage.comment import format_comment


def handle(repo, event):
    run = event["workflow_run"]
    if (event["action"] != "completed" or run["event"] != "pull_request"
            or run["conclusion"] != "failure" or event["repository"]["full_name"] != repo
            or run["name"] != "Pricing tests"):
        return "Skipped unrelated event"
    run_id, attempt = int(run["id"]), int(run["run_attempt"])
    current = api(f"repos/{repo}/actions/runs/{run_id}")
    if (current["run_attempt"] != attempt or current["head_sha"] != run["head_sha"]
            or current["conclusion"] != "failure"):
        return "Skipped superseded run attempt"
    prs = current["pull_requests"]
    if len(prs) != 1:
        return "Skipped run without a unique associated PR"
    number = int(prs[0]["number"])
    marker = f"<!-- ci-triage:{repo}:{run_id}:{attempt} -->"
    endpoint = f"repos/{repo}/issues/{number}/comments"
    pages = json.loads(github("api", "--paginate", "--slurp", endpoint + "?per_page=100"))
    previous_id = None
    for page in pages:
        for comment in page:
            if (comment["user"]["login"] == "github-actions[bot]"
                    and comment["body"].endswith(marker)):
                return f"Already posted comment {comment['id']} for attempt {attempt}"
            last_line = comment["body"].splitlines()[-1:] 
            if (comment["user"]["login"] == "github-actions[bot]" and last_line
                    and last_line[0].startswith(f"<!-- ci-triage:{repo}:{run_id}:")):
                previous_id = int(comment["id"])
    evidence = investigate(repo, run_id)
    if evidence["attempt"] != attempt or evidence["head_sha"] != run["head_sha"]:
        return "Skipped superseded evidence"
    review = diagnose(evidence, "qwen2.5:1.5b")
    check = ("Reproduce the cited assertion at the tested commit. Revert the cited change "
             "locally and rerun the failing test to check whether it explains the failure."
             if review["verdict"] == "accepted" else
             "Open the failed job and inspect its first error alongside the PR diff.")
    body = format_comment(review, check) + "\n" + marker
    if previous_id:
        endpoint = f"repos/{repo}/issues/comments/{previous_id}"
    method = "PATCH" if previous_id else "POST"
    result = json.loads(github("api", "-X", method, endpoint, "-f", "body=" + body))
    return f"Posted {review['verdict']} review: {result['html_url']}"


if __name__ == "__main__":
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    print(handle(os.environ["GITHUB_REPOSITORY"], payload))

