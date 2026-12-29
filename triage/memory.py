"""PostgreSQL history and reviewer feedback for CI triage."""
import argparse
import io
import json
import os
import subprocess
import zipfile

import psycopg
from defusedxml import ElementTree
from psycopg.types.json import Jsonb

from triage.__main__ import api

RATINGS = ("correct", "incorrect", "insufficient-evidence")
SCHEMA = """
CREATE TABLE IF NOT EXISTS triage_run (
    repo text NOT NULL, run_id bigint NOT NULL, attempt int NOT NULL, sha text NOT NULL,
    url text NOT NULL, reported boolean NOT NULL, diagnosis jsonb,
    PRIMARY KEY(repo, run_id, attempt)
);
CREATE TABLE IF NOT EXISTS triage_case (
    repo text NOT NULL, run_id bigint NOT NULL, attempt int NOT NULL,
    nodeid text NOT NULL, outcome text NOT NULL,
    PRIMARY KEY(repo, run_id, attempt, nodeid, outcome),
    FOREIGN KEY(repo, run_id, attempt) REFERENCES triage_run
);
CREATE INDEX IF NOT EXISTS triage_commit_idx ON triage_run(repo, sha);
CREATE TABLE IF NOT EXISTS triage_feedback (
    repo text NOT NULL, run_id bigint NOT NULL, attempt int NOT NULL,
    reviewer text NOT NULL, rating text NOT NULL CHECK
        (rating IN ('correct','incorrect','insufficient-evidence')), note text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(repo, run_id, attempt, reviewer),
    FOREIGN KEY(repo, run_id, attempt) REFERENCES triage_run
);
"""


def connect():
    return psycopg.connect(os.environ["TRIAGE_DATABASE_URL"])


def initialize(db):
    # Serialize first-use DDL when two workflows start against an empty database.
    db.execute("SELECT pg_advisory_xact_lock(6202606)")
    db.execute(SCHEMA)


def cases(xml):
    for case in ElementTree.fromstring(xml).iter("testcase"):
        prop = case.find("./properties/property[@name='pytest_nodeid']")
        if prop is None or not prop.get("value"):
            continue
        outcome = next((name for name in ("error", "failure", "skipped")
                        if case.find(name) is not None), "passed")
        yield prop.get("value"), outcome


def save_report(db, repo, run_id, attempt, sha, url, xml):
    key = (repo, run_id, attempt)
    db.execute("""INSERT INTO triage_run(repo,run_id,attempt,sha,url,reported)
                  VALUES (%s,%s,%s,%s,%s,%s)
                  ON CONFLICT (repo,run_id,attempt) DO UPDATE SET
                  reported=triage_run.reported OR excluded.reported""",
               (*key, sha, url, xml is not None))
    if xml is not None:
        with db.cursor() as cur:
            cur.executemany("INSERT INTO triage_case VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                            [(*key, node, status) for node, status in cases(xml)])


def history(db, repo, sha, node):
    rows = db.execute("""SELECT r.run_id,r.attempt,r.url,c.outcome
        FROM triage_case c JOIN triage_run r USING(repo,run_id,attempt)
        WHERE r.repo=%s AND r.sha=%s AND c.nodeid=%s ORDER BY r.run_id,r.attempt""",
                      (repo, sha, node)).fetchall()
    passed = {(r, a) for r, a, _, s in rows if s == "passed"}
    failed = {(r, a) for r, a, _, s in rows if s == "failure"}
    return {"test": node, "commit": sha,
            "mixed": bool(passed and failed and len(passed | failed) > 1),
            "observations": [{"run": r, "attempt": a, "url": url, "outcome": s}
                             for r, a, url, s in rows]}


def save_diagnosis(db, key, report):
    db.execute("UPDATE triage_run SET diagnosis=%s WHERE (repo,run_id,attempt)=(%s,%s,%s)",
               (Jsonb(report), *key))


def feedback(db, key, reviewer, rating, note):
    found = db.execute("SELECT diagnosis IS NOT NULL FROM triage_run WHERE (repo,run_id,attempt)=(%s,%s,%s)",
                       key).fetchone()
    if not found or not found[0]:
        raise ValueError("No stored diagnosis for this run and attempt.")
    db.execute("""INSERT INTO triage_feedback(repo,run_id,attempt,reviewer,rating,note)
        VALUES (%s,%s,%s,%s,%s,%s)
        ON CONFLICT(repo,run_id,attempt,reviewer) DO UPDATE SET
        rating=excluded.rating,note=excluded.note,updated_at=now()""",
               (*key, reviewer, rating, note))


def download_report(repo, run_id, attempt):
    path = f"repos/{repo}/actions/runs/{run_id}/artifacts?name=junit-{attempt}"
    artifacts = api(path)["artifacts"]
    available = [a for a in artifacts if not a["expired"]]
    if not available:
        return None
    artifact, = available
    limit = 16 * 1024 * 1024
    if artifact["size_in_bytes"] > limit:
        raise ValueError("JUnit artifact exceeds 16 MiB")
    data = subprocess.check_output(["gh", "api", f"repos/{repo}/actions/artifacts/{artifact['id']}/zip"],
                                   timeout=90)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry = archive.getinfo("junit.xml")
        if entry.file_size > limit:
            raise ValueError("JUnit report exceeds 16 MiB")
        return archive.read(entry)


def ingest(repo, run_id, attempt):
    run = api(f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}")
    xml = download_report(repo, run_id, attempt)
    with connect() as db:
        initialize(db)
        save_report(db, repo, run_id, attempt, run["head_sha"],
                    f"{run['html_url']}/attempts/{attempt}", xml)


def mixed_failures(db, key, sha):
    rows = db.execute("""SELECT nodeid FROM triage_case WHERE
        (repo,run_id,attempt)=(%s,%s,%s) AND outcome='failure' ORDER BY nodeid""", key)
    results = [history(db, key[0], sha, node) for (node,) in rows.fetchall()]
    return [result for result in results if any(
        row["outcome"] == "passed" and (row["run"], row["attempt"]) != key[1:]
        for row in result["observations"])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("ingest", "feedback", "history"):
        cmd = commands.add_parser(name)
        cmd.add_argument("repo")
        if name == "history":
            cmd.add_argument("commit")
            cmd.add_argument("nodeid")
        else:
            cmd.add_argument("run_id", type=int)
            cmd.add_argument("attempt", type=int)
        if name == "feedback":
            cmd.add_argument("rating", choices=RATINGS)
            cmd.add_argument("--reviewer", required=True)
            cmd.add_argument("--note", default="")
    args = parser.parse_args()
    if args.action == "ingest":
        ingest(args.repo, args.run_id, args.attempt)
        return
    with connect() as db:
        initialize(db)
        if args.action == "history":
            print(json.dumps(history(db, args.repo, args.commit, args.nodeid), indent=2))
        else:
            feedback(db, (args.repo, args.run_id, args.attempt), args.reviewer, args.rating, args.note)
            print("Feedback saved.")


if __name__ == "__main__":
    main()

