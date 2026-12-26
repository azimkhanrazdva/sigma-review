"""Put the report into the pull request as one comment, and update this comment on the next push.

Called by action.yml. Reads GITHUB_TOKEN, GITHUB_REPOSITORY and GITHUB_API_URL. If the token may not write (in a pull
request from a fork it never may), it warns and does not fail the job.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

MARK = "<!-- sigma-review -->"
LIMIT = 60_000
"""GitHub refuses a comment with more than 65,536 characters."""


def request(method: str, path: str, body: dict[str, str] | None = None) -> Any:
    address = os.environ.get("GITHUB_API_URL", "https://api.github.com") + path
    call = urllib.request.Request(  # noqa: S310
        address,
        method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
            "Content-Type": "application/json",
            "User-Agent": "sigma-review",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(call, timeout=30) as answer:  # noqa: S310
        return json.load(answer)


def find(repository: str, number: int) -> int | None:
    """Our comment from an earlier push. Only one written by a bot: anybody can copy the mark."""
    page = 1
    while True:
        found = request("GET", f"/repos/{repository}/issues/{number}/comments?per_page=100&page={page}")
        for comment in found:
            if comment["body"].startswith(MARK) and (comment.get("user") or {}).get("type") == "Bot":
                return int(comment["id"])
        if len(found) < 100:
            return None
        page += 1


def without_mentions(text: str) -> str:
    """A title such as `@everyone` in a rule must not notify people. Inside `code` GitHub does not look for names."""
    pieces = re.split(r"(```.*?```|`[^`\n]*`)", text, flags=re.DOTALL)
    return "".join(piece if i % 2 else re.sub(r"@(?=\w)", "@\u200b", piece) for i, piece in enumerate(pieces))


def body(report: str, link: str) -> str:
    text = without_mentions(report.strip())
    if len(text) > LIMIT:
        text = text[: text.rfind("\n", 0, LIMIT)]
        if text.count("```") % 2:
            text += "\n```"
        text += "\n\n**The report is longer than a comment may be.**"
    return f"{MARK}\n{text}\n\n[Full report]({link})\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--number", type=int, required=True, help="number of the pull request")
    parser.add_argument("--link", required=True, help="address of the job")
    parser.add_argument("--found", choices=("true", "false"), required=True, help="whether there is something to see")
    args = parser.parse_args(argv)
    repository = os.environ["GITHUB_REPOSITORY"]
    try:
        old = find(repository, args.number)
        if old is None and args.found == "false":
            print("Nothing found, so no comment.")
            return 0
        text = {"body": body(args.report.read_text(encoding="utf-8"), args.link)}
        if old is None:
            answer = request("POST", f"/repos/{repository}/issues/{args.number}/comments", text)
        else:
            answer = request("PATCH", f"/repos/{repository}/issues/comments/{old}", text)
    except (urllib.error.URLError, TimeoutError) as error:
        advice = ""
        if isinstance(error, urllib.error.HTTPError) and error.code in (401, 403, 404):
            advice = " Does the job have the permission pull-requests: write? Pull requests from forks never have it."
        print(f"::warning title=sigma-review::No comment written: {error}.{advice}")
        return 0
    print(f"{'Written' if old is None else 'Updated'}: {answer['html_url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
