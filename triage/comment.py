"""Render a reviewed diagnosis as a Markdown pull request comment."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


def plain(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty comment text")
    value = " ".join(value.split())
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]~])", r"\\\1", value).replace("@", "@\u200b")


def github_link(url):
    if not isinstance(url, str) or not url.startswith("https://github.com/"):
        raise ValueError("Expected a GitHub evidence URL")
    if re.search(r"[\s<>]", url):
        raise ValueError("Invalid evidence URL")
    return f"<{url}>"


def format_comment(report, next_check):
    run = github_link(report["run_url"])
    verdict = report["verdict"]
    if verdict == "escalated":
        return (f"**Human review needed**\n\n{plain(report['reason'])}\n\n"
                f"[Workflow run]({run})\n\n**Next check**\n\n{plain(next_check)}\n")
    if verdict != "accepted":
        raise ValueError("Expected an accepted or escalated review")
    proposal = report["proposal"]
    lines = ["**Likely cause**", "", plain(proposal["cause"]), "", "**Evidence**", ""]
    if not proposal["citations"]:
        raise ValueError("Accepted diagnosis has no citations")
    for citation in proposal["citations"]:
        key = citation["id"]
        url = report["sources"][key]
        link = github_link(url)
        path = urlsplit(url).path
        label = "Failed step log" if key.startswith("log-") else "Changed file " + plain(path.rsplit("/", 1)[-1])
        quote = citation["quote"].strip()
        if not quote:
            raise ValueError("Empty citation")
        if key.startswith("diff-"):
            changes = [row for row in quote.splitlines() if row.startswith(("-", "+"))]
            if changes:
                quote = "\n".join(changes)
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", quote)), default=0))
        lines.extend([f"[{label}]({link})", "", fence, quote, fence, ""])
    lines.extend(["**Next check**", "", plain(next_check), ""])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnosis", type=Path)
    parser.add_argument("--next-check", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = json.loads(args.diagnosis.read_text(encoding="utf-8"))
        comment = format_comment(report, args.next_check)
        if args.output:
            args.output.write_text(comment, encoding="utf-8")
        else:
            print(comment, end="")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"Cannot format diagnosis: {error}\n")


if __name__ == "__main__":
    main()
