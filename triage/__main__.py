import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote


def github(*args):
    executable = shutil.which("gh")
    if not executable:
        raise RuntimeError("Install GitHub CLI and add gh to PATH.")
    result = subprocess.run(
        [executable, *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=90,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "GitHub CLI request failed")
    return result.stdout


def api(path):
    return json.loads(github("api", path))


def excerpt(lines):
    # Keep the first failure context as well as the final runner summary.
    marker = next((i for i, line in enumerate(lines)
                   if re.search(r"^E\s+|Traceback \(|##\[error\]", line)), len(lines))
    start = max(0, marker - 6)
    positions = sorted(set(range(start, min(start + 22, len(lines))))
                       | set(range(max(0, len(lines) - 12), len(lines))))
    return [{"step_line": i + 1, "text": lines[i][:2000]} for i in positions]


def investigate(repo, run_id):
    root = f"repos/{repo}"
    run = api(f"{root}/actions/runs/{run_id}")
    attempt = run["run_attempt"]
    report = {
        "repository": repo, "run_id": run_id, "attempt": attempt,
        "run_url": run["html_url"], "conclusion": run["conclusion"],
        "head_sha": run["head_sha"], "failed_jobs": [], "pull_requests": [],
        "limitations": [],
    }
    jobs_path = f"{root}/actions/runs/{run_id}/attempts/{attempt}/jobs?per_page=100"
    pages = json.loads(github("api", "--paginate", "--slurp", jobs_path))
    for job in (job for page in pages for job in page["jobs"]):
        if job["conclusion"] not in {"failure", "timed_out", "startup_failure"}:
            continue
        evidence = {"name": job["name"], "url": job["html_url"], "steps": []}
        report["failed_jobs"].append(evidence)
        try:
            logs = github("run", "view", "--repo", repo, "--job", str(job["id"]),
                          "--log-failed")
        except RuntimeError as error:
            report["limitations"].append(f"Job {job['id']} logs unavailable: {error}")
            logs = ""
        for step in job["steps"]:
            if step["conclusion"] not in {"failure", "timed_out"}:
                continue
            prefix = f"{job['name']}\t{step['name']}\t"
            lines = [re.sub(r"^\S+Z ", "", row[len(prefix):])
                     for row in logs.splitlines() if row.startswith(prefix)]
            evidence["steps"].append({
                "name": step["name"], "number": step["number"],
                "url": f"{job['html_url']}#step:{step['number']}:1",
                "excerpt": excerpt(lines),
            })
            if not lines:
                report["limitations"].append(f"No excerpt for {job['name']}: {step['name']}")
    if not run["pull_requests"]:
        report["limitations"].append("GitHub supplied no associated PR for this run.")
    for pr in run["pull_requests"]:
        base, head = pr["base"]["sha"], pr["head"]["sha"]
        comparison = api(f"{root}/compare/{base}...{head}?per_page=1")
        files = []
        for file in comparison.get("files", []):
            patch = file.get("patch")
            path = quote(file["filename"], safe="/")
            url = f"https://github.com/{repo}/blob/{head}/{path}"
            if file["status"] == "removed":
                url = f"https://github.com/{repo}/blob/{base}/{path}"
            if patch:
                position = re.search(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", patch, re.M)
                if position:
                    removed = file["status"] == "removed"
                    line = int(position.group(1 if removed else 2))
                    for row in patch[position.end():].splitlines()[1:]:
                        if row.startswith("-" if removed else "+"):
                            url += f"#L{line}"
                            break
                        if row.startswith(" "):
                            line += 1
            files.append({"path": file["filename"], "status": file["status"],
                          "url": url, "patch": patch})
            if patch is None:
                report["limitations"].append(f"No text patch for {file['filename']}")
        if len(files) == 300:
            report["limitations"].append("Comparison reached GitHub's 300-file limit.")
        report["pull_requests"].append({
            "number": pr["number"], "url": f"https://github.com/{repo}/pull/{pr['number']}",
            "base_sha": base, "head_sha": head, "files": files,
        })
    return report


def main():
    parser = argparse.ArgumentParser(description="Collect evidence for a GitHub Actions run")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("investigate")
    command.add_argument("repository", metavar="OWNER/REPO")
    command.add_argument("run_id", type=int)
    command.add_argument("--output", type=Path, help="Write JSON to this file")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repository) or args.run_id <= 0:
        parser.error("Expected OWNER/REPO and a positive run ID")
    try:
        report = investigate(args.repository, args.run_id)
        data = json.dumps(report, indent=2)
        if args.output:
            args.output.write_text(data + "\n", encoding="utf-8")
        else:
            print(data)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"Evidence collection failed: {error}")


if __name__ == "__main__":
    main()

