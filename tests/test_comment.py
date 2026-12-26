from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

import comment

LINK = "https://github.com/a/b/actions/runs/1"


class GitHub:
    """As much of the API as comment.py uses."""

    def __init__(self) -> None:
        self.comments: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.refuse = False

    def add(self, text: str, kind: str) -> None:
        self.comments.append({"id": len(self.comments) + 1, "body": text, "user": {"type": kind}, "html_url": "url"})


@pytest.fixture
def github(monkeypatch: pytest.MonkeyPatch) -> Iterator[GitHub]:
    state = GitHub()

    class Handler(BaseHTTPRequestHandler):
        def answer(self, code: int, value: object) -> None:
            data = json.dumps(value).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def handle_any(self) -> None:
            state.calls.append(f"{self.command} {self.path}")
            assert self.headers["Authorization"] == "Bearer secret"
            text = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}").get("body", "")
            if self.command == "GET":
                page = int(self.path.rsplit("=", 1)[1])
                self.answer(200, state.comments[(page - 1) * 100 : page * 100])
            elif state.refuse:
                self.answer(403, {"message": "Resource not accessible by integration"})
            elif self.command == "POST":
                state.add(text, "Bot")
                self.answer(201, state.comments[-1])
            else:
                changed = state.comments[int(self.path.rsplit("/", 1)[1]) - 1]
                changed["body"] = text
                self.answer(200, changed)

        do_GET = do_POST = do_PATCH = handle_any

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GITHUB_API_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("GITHUB_REPOSITORY", "a/b")
    yield state
    server.shutdown()
    server.server_close()


def run(folder: Path, text: str, found: str = "true") -> int:
    report = folder / "report.md"
    report.write_text(text, encoding="utf-8")
    return comment.main(["--report", str(report), "--number", "7", "--link", LINK, "--found", found])


def test_the_next_push_updates_the_comment(github: GitHub, tmp_path: Path) -> None:
    assert run(tmp_path, "first") == 0
    assert run(tmp_path, "second") == 0
    assert [item["body"] for item in github.comments] == [f"{comment.MARK}\nsecond\n\n[Full report]({LINK})\n"]
    assert github.calls[1::2] == ["POST /repos/a/b/issues/7/comments", "PATCH /repos/a/b/issues/comments/1"]


def test_no_comment_if_nothing_was_found(github: GitHub, tmp_path: Path) -> None:
    assert run(tmp_path, "fine", "false") == 0
    assert github.comments == []


def test_a_repaired_rule_updates_the_old_comment(github: GitHub, tmp_path: Path) -> None:
    run(tmp_path, "bad")
    run(tmp_path, "fine now", "false")
    assert "fine now" in github.comments[0]["body"]


def test_comments_of_people_stay(github: GitHub, tmp_path: Path) -> None:
    copied = f"{comment.MARK}\nI copied this"
    github.add(copied, "User")
    run(tmp_path, "report")
    assert github.comments[0]["body"] == copied
    assert len(github.comments) == 2


def test_finds_the_comment_on_a_later_page(github: GitHub, tmp_path: Path) -> None:
    for _ in range(100):
        github.add("talk", "User")
    github.add(f"{comment.MARK}\nold", "Bot")
    run(tmp_path, "new")
    assert len(github.comments) == 101
    assert "new" in github.comments[100]["body"]


def test_no_right_to_write(github: GitHub, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    github.refuse = True
    assert run(tmp_path, "report") == 0
    assert "pull-requests: write" in capsys.readouterr().out


def test_no_connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("GITHUB_API_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("GITHUB_TOKEN", "secret")
    monkeypatch.setenv("GITHUB_REPOSITORY", "a/b")
    assert run(tmp_path, "report") == 0
    assert "::warning" in capsys.readouterr().out


def test_a_rule_cannot_notify_people() -> None:
    text = comment.body("Rule by @octocat, `user@corp`\n```\n@name\n```", LINK)
    assert "@octocat" not in text
    assert "`user@corp`" in text
    assert "\n@name\n" in text


def test_a_long_report_is_cut_at_a_line() -> None:
    text = comment.body("```\n" + "a line of the report\n" * 9000, LINK)
    assert len(text) < 65_536
    assert "a line of the report\n```\n\n**The report is longer" in text
