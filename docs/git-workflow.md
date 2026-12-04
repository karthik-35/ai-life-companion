# Permanent ALC GitHub delivery workflow

Milestone 1A was verified and pushed at `4227657`; Milestone 1B at `1d80cdf`.
Milestone 1C was verified and pushed at `0850d63` with message
`feat: add persistent AI chat and provider integration`. Subsequent changes retain
the foundation, authentication, and chat gates. The bootstrap commands below
are retained for reference; do not reinitialize or replace the existing checkout/remote.

Expected account/repository: **karthik-35/ai-life-companion**. New repository
visibility: **PRIVATE**. Integration branch: **main**. Remote: **origin**.

The policy in `AGENTS.md` requires a commit and verified push after every
successfully completed major feature/milestone. It does not authorize pushing
unfinished work as a completed milestone, rewriting history, or changing visibility.
An explicit task instruction to withhold commits/pushes takes precedence; the
portfolio review changes must remain uncommitted until the user approves.

## Authentication and repository setup

In your regular macOS terminal:

```sh
cd ~/Desktop/ai-life-companion
gh --version
gh auth status
gh api user --jq .login
```

If authentication fails in that terminal, authenticate interactively:

```sh
gh auth login --hostname github.com --web
```

Never paste credentials into chats, files, scripts, or commit messages. The API
username must be `karthik-35`; a different account blocks remote mutations.

```sh
make github-setup
```

The helper first verifies identity, initializes this existing project with `main`
only if needed, preserves the configured author identity, checks any existing
`origin`, and checks the repository through GitHub's API. Only an authenticated
HTTP 404 permits a creation attempt; network/authentication errors stop setup.
It creates the private repository with the requested description, verifies the
returned owner and private visibility, and configures `origin` and a repository-local
GitHub CLI credential helper. It does not create commits or push. Existing unrelated
fetch/push URLs and existing public visibility are left unchanged and stop setup.

The expected URL is `https://github.com/karthik-35/ai-life-companion`.
Its existence is not assumed until the authenticated lookup succeeds. The helper
does not retry an uncertain creation, and a rerun always checks existence first.

## Before the first push

```sh
git status --short --branch
git remote -v
git ls-remote --heads origin
```

If any remote branches exist, fetch and review their history before proceeding:

```sh
git fetch origin
git log --all --oneline --decorate --graph
```

Do not force a new local history over an existing repository. Preserve remote work
and resolve its relationship to the local project before integrating into main.

## Verification and staged security review

Implement and test each milestone; use a feature branch when its size warrants one.
Update documentation. Milestone 1C requires **all** of `make verify` to pass, along
with reproducible installation from the reviewed locks. Blocked/skipped gates
prevent milestone completion. Retain the previously verified foundation checks.

Before staging, inspect the full candidate file list and ignore behavior:

```sh
git ls-files --others --exclude-standard
git check-ignore .env .venv/ .cache/ .local/ frontend/node_modules/ frontend/dist/
git ls-files -- .env '.env.*' '*.key' '*.pem' '*.db' '*.sqlite*'
```

Only clearly marked `.env.example` and `.env.test.example` are acceptable environment
files. Check previously tracked files separately; adding ignore rules does not
untrack secrets. Review source and data files for credentials and personal data.

For the verified chat milestone, stage only intended project paths:

```sh
git add .env.example .github/workflows/ci.yml AGENTS.md README.md Makefile \
  compose.yaml backend frontend scripts docs
git diff --cached --name-only
git diff --cached --stat
git diff --cached --check
git diff --cached
```

Confirm the staged diff contains no secrets, private keys, local databases, journal
data, virtual environments, caches, generated builds, or unrelated personal files.
If anything is uncertain, leave it uncommitted until reviewed. Never add `.env`.

## Commit, push, and confirm

Only after full verification, staged review, and safe integration into `main`:

```sh
git commit -m "feat: add persistent AI chat and provider integration"
git push origin main
git rev-parse HEAD
git ls-remote origin refs/heads/main
git status --short --branch
git log -1 --oneline
git remote -v
```

The local HEAD and remote main hashes must match. Report that hash, push result,
actual test results, and milestone status. A failed/uncertain push requires a remote
read before any retry; never force-push. Future milestones use descriptive messages
such as `feat(chat): implement persistent AI conversations` after their own successful
verification. Avoid commits solely for trivial edits or to enable repository creation.
