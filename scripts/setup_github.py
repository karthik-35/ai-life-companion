"""Configure ALC's private GitHub repository; never commit or push."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "karthik-35/ai-life-companion"
EXPECTED_USER = "karthik-35"
DESCRIPTION = (
    "Authenticated AI chat with persistent PostgreSQL history, streaming OpenAI/Ollama "
    "adapters, and fenced, idempotent turn persistence. React + FastAPI."
)
REMOTE_URL = f"https://github.com/{REPOSITORY}.git"
ALLOWED_REMOTES = {
    REMOTE_URL,
    REMOTE_URL.removesuffix(".git"),
    f"git@github.com:{REPOSITORY}.git",
}


def run(*arguments: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        arguments, cwd=ROOT, capture_output=True, text=True, check=check
    )


def main() -> None:
    # Verify identity before even initializing Git or creating an external repository.
    identity = run("gh", "api", "user", "--jq", ".login", check=False)
    if identity.returncode:
        raise SystemExit(
            "GitHub identity unavailable. Run gh auth status in your regular terminal."
        )
    if identity.stdout.strip() != EXPECTED_USER:
        raise SystemExit(
            "Wrong GitHub account. Expected karthik-35; no repository changes made."
        )

    if not (ROOT / ".git").exists():
        parent = run("git", "rev-parse", "--show-toplevel", check=False)
        if parent.returncode == 0:
            raise SystemExit(
                "Project belongs to another Git checkout; inspect it before initialization."
            )
        run("git", "init", "-b", "main")
    checkout = run("git", "rev-parse", "--show-toplevel").stdout.strip()
    if Path(checkout).resolve() != ROOT.resolve():
        raise SystemExit("Git root does not match the ALC directory")

    remotes = run("git", "remote").stdout.splitlines()
    if "origin" in remotes:
        if (
            run("git", "remote", "get-url", "origin").stdout.strip()
            not in ALLOWED_REMOTES
        ):
            raise SystemExit("Existing origin is unrelated; it was not changed")
        push_urls = run(
            "git", "remote", "get-url", "--push", "--all", "origin"
        ).stdout.splitlines()
        if any(url not in ALLOWED_REMOTES for url in push_urls):
            raise SystemExit(
                "Existing origin push URL is unrelated; it was not changed"
            )

    for field in ("user.name", "user.email"):
        value = run("git", "config", "--get", field, check=False)
        if value.returncode or not value.stdout.strip():
            raise SystemExit(
                f"Configure your Git {field} in your regular terminal, then retry"
            )
        run("git", "config", "--local", field, value.stdout.strip())

    result = run("gh", "api", f"repos/{REPOSITORY}", check=False)
    if result.returncode:
        if "(HTTP 404)" not in result.stderr:
            raise SystemExit(
                "Repository lookup failed; absence is unconfirmed, so nothing was created"
            )
        created = run(
            "gh",
            "repo",
            "create",
            REPOSITORY,
            "--private",
            "--description",
            DESCRIPTION,
            check=False,
        )
        if created.returncode:
            raise SystemExit(
                "Repository creation failed or is uncertain; inspect GitHub before retrying"
            )
        result = run("gh", "api", f"repos/{REPOSITORY}")
    repository = json.loads(result.stdout)
    if (
        repository.get("full_name") != REPOSITORY
        or repository.get("private") is not True
    ):
        raise SystemExit(
            "Expected private repository was not confirmed; visibility was not changed"
        )

    if "origin" not in remotes:
        run("git", "remote", "add", "origin", REMOTE_URL)
    for key, value in (
        ("push.default", "simple"),
        ("pull.ff", "only"),
        ("fetch.prune", "true"),
    ):
        run("git", "config", "--local", key, value)
    run(
        "git",
        "config",
        "--local",
        "--replace-all",
        "credential.https://github.com.helper",
        "",
    )
    run(
        "git",
        "config",
        "--local",
        "--add",
        "credential.https://github.com.helper",
        "!gh auth git-credential",
    )
    print(f"Configured private repository: https://github.com/{REPOSITORY}")
    print(
        "No commit or push performed. Complete make verify and the staged security review first."
    )


if __name__ == "__main__":
    try:
        main()
    except (subprocess.CalledProcessError, FileNotFoundError, json.JSONDecodeError):
        # Captured subprocess output may contain private details; do not dump it.
        raise SystemExit(
            "GitHub setup failed; check CLI installation, authentication, and execution permissions"
        ) from None
