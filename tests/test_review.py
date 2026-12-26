from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest

from review import main

RULE = """title: {title}
id: {number}
level: high
logsource:
  product: windows
  category: process_creation
detection:
  selection:
    Image|endswith:
{images}
{filter}  condition: selection{end}
"""
Write = Callable[..., None]


def rule(title: str, *images: str, number: int = 1, exclude: str = "") -> str:
    lines = "\n".join(f"      - '\\{image}'" for image in images)
    text = f"  filter:\n    CommandLine|contains: '{exclude}'\n" if exclude else ""
    end = " and not filter" if exclude else ""
    return RULE.format(title=title, number=number, images=lines, filter=text, end=end)


def git(*arguments: str) -> None:
    subprocess.run(["git", *arguments], check=True, capture_output=True)


def commit(files: dict[str, str | None]) -> None:
    for name, text in files.items():
        path = Path(name)
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    git("add", "-A")
    git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x", "--allow-empty")


@pytest.fixture(autouse=True)
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    git("init", "-qb", "main")
    commit(
        {
            "rules/shells.yml": rule("Shells", "cmd.exe", "powershell.exe"),
            "rules/net.yml": rule("Net", "net.exe", number=2, exclude="old exclusion"),
            "README.md": "x",
        }
    )
    git("checkout", "-qb", "work")


def run(*arguments: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = main(["--base", "main", *arguments])
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_nothing_changed(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"README.md": "y", "other/x.yml": rule("Other", "x.exe")})
    assert run(capsys=capsys) == (0, "## Sigma review\n\nNo Sigma rules changed.\n\n")


def test_a_good_change(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"rules/shells.yml": rule("Shells", "cmd.exe", "powershell.exe", "pwsh.exe")})
    code, text = run("--fail-on", "lost,holes,repeats", capsys=capsys)
    assert code == 0
    assert "No rule loses events." in text and "No new ones." in text and "adds something" in text


def test_lost_events(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"rules/shells.yml": rule("Shells", "cmd.exe")})
    code, text = run(capsys=capsys)
    assert code == 1 and "powershell.exe" in text
    assert run("--fail-on", "none", capsys=capsys)[0] == 0
    assert run("--fail-on", "repeats", capsys=capsys)[0] == 0


def test_a_deleted_rule(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"rules/shells.yml": None})
    code, text = run(capsys=capsys)
    assert code == 1 and "Shells" in text


def test_only_new_holes(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"rules/net.yml": rule("Net", "net.exe", "net1.exe", number=2, exclude="old exclusion")})
    code, text = run("--fail-on", "holes", capsys=capsys)
    assert code == 0 and "No new ones." in text
    no_id = rule("Net", "net.exe", exclude="old exclusion").replace("id: 1\n", "")
    commit({"rules/net.yml": no_id})
    git("branch", "-f", "main")
    commit({"rules/net.yml": no_id.replace("high", "medium")})
    code, text = run("--fail-on", "holes", capsys=capsys)
    assert code == 0 and "No new ones." in text
    commit({"rules/shells.yml": rule("Shells", "cmd.exe", "powershell.exe", exclude="backup job")})
    code, text = run("--fail-on", "holes", capsys=capsys)
    assert code == 1 and "backup job" in text and "old exclusion" not in text


def test_a_rule_that_repeats(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"rules/new folder/cmd.yml": rule("Only cmd", "cmd.exe", number=3)})
    code, text = run("--fail-on", "repeats", capsys=capsys)
    assert code == 1 and "| Only cmd (high)" in text and "Shells (high)" in text


def test_changes_on_the_main_branch_do_not_count(capsys: pytest.CaptureFixture[str]) -> None:
    git("checkout", "-q", "main")
    commit({"rules/shells.yml": rule("Shells", "cmd.exe")})
    git("checkout", "-q", "work")
    commit({"rules/new.yml": rule("New", "x.exe", number=3)})
    code, text = run(capsys=capsys)
    assert code == 0 and "powershell" not in text


def test_a_broken_rule(capsys: pytest.CaptureFixture[str]) -> None:
    commit({"rules/new.yml": "title: [\n"})
    code, text = run("--fail-on", "none", capsys=capsys)
    assert code == 2 and "could not be read" in text


@pytest.mark.parametrize("base", ["nothing", "", "0" * 40, "--output=x"])
def test_a_wrong_base(base: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([f"--base={base}"]) == 2
    assert "sigma-review:" in capsys.readouterr().err


def test_options(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    report = tmp_path / "report.md"
    assert run("--output", str(report), capsys=capsys)[0] == 0
    assert report.read_text(encoding="utf-8").startswith("## Sigma review")
    with pytest.raises(SystemExit):
        run("--fail-on", "everything", capsys=capsys)


@pytest.mark.parametrize(
    ("images", "found"), [(("cmd.exe",), "true"), (("cmd.exe", "powershell.exe", "sh.exe"), "false")]
)
def test_output_for_the_action(images: tuple[str, ...], found: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_OUTPUT", "outputs")
    commit({"rules/shells.yml": rule("Shells", *images)})
    assert main(["--base", "main", "--fail-on", "none"]) == 0
    assert Path("outputs").read_text(encoding="utf-8") == f"found={found}\n"
