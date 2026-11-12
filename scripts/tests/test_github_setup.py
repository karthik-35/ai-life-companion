import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "alc_github_setup", Path(__file__).resolve().parents[1] / "setup_github.py"
)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def fake_cli(
    monkeypatch,
    tmp_path,
    *,
    username="karthik-35",
    lookup_error=None,
    origin=None,
    private=True,
):
    (tmp_path / ".git").mkdir()
    monkeypatch.setattr(setup, "ROOT", tmp_path)
    calls = []

    def run(*arguments, check=True):
        calls.append(arguments)
        code, output, error = 0, "", ""
        if arguments[:3] == ("gh", "api", "user"):
            output = username
        elif arguments == ("git", "rev-parse", "--show-toplevel"):
            output = str(tmp_path)
        elif arguments == ("git", "remote"):
            output = "origin" if origin else ""
        elif arguments[:3] == ("git", "remote", "get-url"):
            output = origin or ""
        elif arguments[:3] == ("git", "config", "--get"):
            output = (
                "test-author" if arguments[3] == "user.name" else "test@example.invalid"
            )
        elif arguments == ("gh", "api", f"repos/{setup.REPOSITORY}"):
            failure = (
                lookup_error.pop(0) if isinstance(lookup_error, list) else lookup_error
            )
            if failure:
                code, error = 1, failure
            else:
                output = json.dumps({"full_name": setup.REPOSITORY, "private": private})
        return subprocess.CompletedProcess(arguments, code, output, error)

    monkeypatch.setattr(setup, "run", run)
    return calls


def test_wrong_account_stops_before_any_git_or_remote_mutation(monkeypatch, tmp_path):
    calls = fake_cli(monkeypatch, tmp_path, username="different-account")
    with pytest.raises(SystemExit, match="Wrong GitHub account"):
        setup.main()
    assert calls == [("gh", "api", "user", "--jq", ".login")]


def test_network_failure_never_creates_a_repository(monkeypatch, tmp_path):
    calls = fake_cli(
        monkeypatch, tmp_path, lookup_error="error connecting to api.github.com"
    )
    with pytest.raises(SystemExit, match="absence is unconfirmed"):
        setup.main()
    assert not any(command[:3] == ("gh", "repo", "create") for command in calls)


def test_unrelated_origin_is_preserved(monkeypatch, tmp_path):
    calls = fake_cli(
        monkeypatch, tmp_path, origin="https://github.com/example/other.git"
    )
    with pytest.raises(SystemExit, match="origin is unrelated"):
        setup.main()
    assert not any(
        command[:2] == ("gh", "api") and "repos/" in command[2] for command in calls
    )
    assert not any(command[:3] == ("git", "remote", "add") for command in calls)


def test_existing_private_repository_is_reused_without_commit_or_push(
    monkeypatch, tmp_path
):
    calls = fake_cli(monkeypatch, tmp_path)
    setup.main()
    assert ("git", "remote", "add", "origin", setup.REMOTE_URL) in calls
    assert not any(command[:3] == ("gh", "repo", "create") for command in calls)
    assert not any(
        command[:2] in {("git", "commit"), ("git", "push")} for command in calls
    )


def test_authenticated_404_creates_one_private_repository_without_pushing(
    monkeypatch, tmp_path
):
    calls = fake_cli(
        monkeypatch, tmp_path, lookup_error=["gh: Not Found (HTTP 404)", None]
    )
    setup.main()
    creations = [
        command for command in calls if command[:3] == ("gh", "repo", "create")
    ]
    assert creations == [
        (
            "gh",
            "repo",
            "create",
            setup.REPOSITORY,
            "--private",
            "--description",
            setup.DESCRIPTION,
        )
    ]
    assert not any(
        command[:2] in {("git", "commit"), ("git", "push")} for command in calls
    )


def test_public_repository_visibility_is_preserved_and_setup_stops(
    monkeypatch, tmp_path
):
    calls = fake_cli(monkeypatch, tmp_path, private=False)
    with pytest.raises(SystemExit, match="Expected private repository"):
        setup.main()
    assert not any(command[:3] == ("gh", "repo", "edit") for command in calls)
    assert not any(command[:3] == ("git", "remote", "add") for command in calls)
