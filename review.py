"""Review the Sigma rules that changed since a commit, with sigma-shift, sigma-holes and sigma-overlap.

    pip install -r requirements.txt
    python review.py --base main --rules rules

exit codes: 0 fine; 1 a check from --fail-on found something; 2 something could not be read
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

CHECKS = ("lost", "holes", "repeats")


@dataclass(frozen=True)
class Part:
    check: str
    title: str
    code: int
    """0 nothing found, 1 something found, 2 could not be read."""
    text: str
    clean: str
    """What to say if nothing was found."""


class ReviewError(Exception):
    pass


def git(*arguments: str) -> bytes:
    done = subprocess.run(["git", *arguments], capture_output=True, check=False)  # noqa: S603, S607
    if done.returncode:
        raise ReviewError(done.stderr.decode("utf-8", "replace").strip())
    return done.stdout


def tool(module: str, *arguments: str, folder: Path | None = None) -> tuple[int, str]:
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-X", "utf8", "-m", module, *arguments], capture_output=True, check=False, cwd=folder
    )
    text = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n").strip()
    problems = done.stderr.decode("utf-8", "replace").replace("\r\n", "\n").strip()
    if done.returncode not in (0, 1) or not text and problems:
        text += f"\n\n```\n{problems[-3000:].replace('```', '')}\n```"
        return 2, text.strip()
    return done.returncode, text


def changed_files(base: str, rules: str) -> tuple[str, list[str], bool]:
    """The commit where the branch began, the new and changed files since then, and whether anything changed at all."""
    if not base or set(base) == {"0"}:
        raise ReviewError("there is no commit to compare with; set the input base")
    if base.startswith("-"):
        raise ReviewError(f"{base!r} is not a commit")
    try:
        start = git("merge-base", base, "HEAD").decode().strip()
    except ReviewError as error:
        raise ReviewError(
            f"cannot compare with {base}: {error}\nDid actions/checkout run with fetch-depth: 0?"
        ) from error

    def names(kinds: str) -> list[str]:
        found = git("diff", "--name-only", "-z", "--no-renames", f"--diff-filter={kinds}", start, "HEAD", "--", rules)
        return [name for name in found.decode().split("\0") if name.lower().endswith((".yml", ".yaml"))]

    return start, names("AM"), bool(names("AMD"))


def review(base: str, rules: str) -> list[Part]:
    start, files, any_change = changed_files(base, rules)
    if not any_change:
        return []
    code, text = tool("sigma_shift", "--git", "--path", rules, "--format", "markdown", start, "HEAD")
    parts = [Part("lost", "What the rules no longer catch", code, text, "No rule loses events.")]
    if not files:
        return parts
    with tempfile.TemporaryDirectory() as folder:
        # The old versions keep their names, because sigma-holes knows a rule without an id by its file.
        baseline, before = Path(folder, "baseline.json"), Path(folder, "before")
        old = []
        for name in files:
            try:
                content = git("show", f"{start}:{name}")
            except ReviewError:  # the file is new
                continue
            Path(before, name).parent.mkdir(parents=True, exist_ok=True)
            Path(before, name).write_bytes(content)
            old.append(name)
        known = []
        if old and tool("sigma_holes", *old, "--write-baseline", str(baseline), folder=before)[0] == 0:
            known = ["--baseline", str(baseline)]
        code, text = tool("sigma_holes", *files, *known, "--format", "markdown")
        parts.append(Part("holes", "New exclusions that an attacker can use", code, text, "No new ones."))
    new = [argument for name in files for argument in ("--new", name)]
    code, text = tool("sigma_overlap", rules, *new, "--markdown", "--check")
    parts.append(Part("repeats", "Rules that repeat other rules", code, text, "Every changed rule adds something."))
    return parts


def to_markdown(parts: list[Part]) -> str:
    if not parts:
        return "## Sigma review\n\nNo Sigma rules changed.\n"
    lines = ["## Sigma review", "", "| Check | Result |", "|---|---|"]
    words = {0: "fine", 1: "**look at this**", 2: "**could not be read**"}
    lines += [f"| {part.title} | {words[part.code]} |" for part in parts]
    for part in parts:
        # This report has its own heading for each part. Those inside a part must be smaller.
        text = re.sub(r"\A#+ .*\n+", "", part.text)
        text = re.sub(r"^(#+) ", r"##\1 ", text, flags=re.MULTILINE)
        lines += ["", f"### {part.title}", "", part.clean if part.code == 0 else text]
    return "\n".join(lines) + "\n"


def _checks(text: str) -> list[str]:
    names = [name.strip() for name in text.split(",") if name.strip() not in ("", "none")]
    if unknown := set(names) - set(CHECKS):
        raise argparse.ArgumentTypeError(f"unknown: {', '.join(sorted(unknown))}; there are {', '.join(CHECKS)}, none")
    return names


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True, help="commit or branch to compare with")
    parser.add_argument("--rules", default="rules", help="folder with the rules (rules)")
    parser.add_argument("--fail-on", type=_checks, default=["lost"], help="lost, holes, repeats or none (lost)")
    parser.add_argument("--output", type=Path, help="write the report to this file too")
    args = parser.parse_args(argv)
    try:
        parts = review(args.base, args.rules)
    except ReviewError as error:
        print(f"sigma-review: {error}", file=sys.stderr)
        return 2
    report = to_markdown(parts)
    if args.output:
        args.output.write_text(report, encoding="utf-8", newline="\n")
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(report)
    if outputs := os.environ.get("GITHUB_OUTPUT"):
        with open(outputs, "a", encoding="utf-8") as file:
            file.write(f"found={str(any(part.code for part in parts)).lower()}\n")
    if any(part.code == 2 for part in parts):
        return 2
    return int(any(part.code == 1 and part.check in args.fail_on for part in parts))


if __name__ == "__main__":
    sys.exit(main())
