# AI Life Companion engineering policy

This file applies to this entire repository and future ALC milestones.

## Scope and preservation

- Inspect the existing repository, branch, status, README, Makefile, architecture,
  and applicable instructions before changing code. Preserve unrelated work.
- Complete the requested milestone only. Milestone 1A was verified and pushed at
  `4227657`. Milestone 1B was verified and pushed at `1d80cdf`. Milestone 1C adds persistent
  authenticated AI chat and OpenAI/Ollama provider integration. Do not implement
  voice AI, user journals, agents, autonomous actions, or long-term memory.
- Add meaningful automated tests and run the actual Makefile quality gates.
  Investigate failures, fix defects, and rerun relevant checks. Never weaken tests
  or replace PostgreSQL integration with SQLite to obtain passing results.
- A skipped, blocked, or unexecuted required check is not successful verification.
  Respect sandbox restrictions; request execution permissions only when supported.
  Record exact failures and host-side commands when execution is blocked.

## Permanent milestone delivery workflow

For EVERY major feature or development milestone:

1. Inspect the existing repository and preserve all unrelated changes.
2. Implement the requested feature within its authorized scope.
3. Add meaningful automated tests.
4. Run all applicable quality checks, including integration and runtime checks.
5. Fix discovered defects and repeat relevant verification.
6. Review security and Git changes, including the staged diff and file list.
7. Update documentation, architecture decisions, and actual validation results.
8. After successful verification, create a descriptive Git commit.
9. Push the completed milestone to `origin` without requesting redundant approval.
10. Verify the remote branch contains the exact pushed commit.
11. Report the commit hash, push result, and VERIFIED or NOT VERIFIED status.

The user has explicitly authorized this commit-and-push workflow for successfully
verified major milestones. Do not push unfinished work as a completed milestone.
Do not create unnecessary commits for trivial edits or dummy commits for GitHub
repository creation. For larger features, use an appropriate feature branch when
useful and integrate into `main` only after verification and controlled review.

## Git and GitHub boundaries

- Expected account and repository: `karthik-35/ai-life-companion`.
- Remote name: `origin`. Default integration branch: `main`.
- Authenticate through GitHub CLI. Verify `gh api user --jq .login` returns
  `karthik-35` before repository creation or pushing. Stop remote mutations if a
  different account is authenticated or identity cannot be verified.
- The repository must be PRIVATE when created. Never change an existing
  repository's visibility without explicit user approval.
- Check whether the repository exists before creating it. A network/authentication
  failure does not mean the repository is absent. Create only after an authenticated
  API response establishes absence. Do not create duplicates.
- Do not replace an unrelated `origin`, force-push, amend published commits,
  rebase shared history, or otherwise rewrite history without explicit approval.
- Inspect existing remote history before the first push. If it contains commits,
  fetch and review them; preserve both histories and stop for direction when their
  relationship is unclear. Never force an initial local history over remote work.
- Preserve the user's configured author identity. Do not guess personal credentials.

## Security review before EVERY commit or push

- Review the entire candidate/staged file list and `git diff --cached`.
- Exclude `.env` files, credentials, API keys, tokens, private keys, personal journal
  data, local databases, caches, virtual environments, and generated build outputs.
- `.env.example` and `.env.test.example` may contain clearly marked local-only
  example values; never copy actual credentials into them.
- Verify ignore behavior with `git check-ignore`; do not rely on `.gitignore`
  alone if a sensitive file was previously tracked.
- Never print passwords, access tokens, keychain contents, or private credentials.
- Verify the staged diff contains only intended project changes before committing.

## Milestone 1A acceptance

Follow `docs/verification.md`. All required frontend, backend, PostgreSQL/pgvector,
migration, Vite proxy, startup, and real database failure/recovery checks must pass.
The frontend lockfile must exist and `npm ci` must succeed. Do not commit or push
Milestone 1A as complete until these conditions are verified.

## Commit messages

Milestone 1B must pass the authentication and isolation gates in
`docs/verification.md` and `docs/authentication.md` before commit/push. Use the
user-requested message `feat: add secure authentication and user isolation`.
Milestone 1C was explicitly authorized on 2026-11-17. It must pass the complete
`make verify` workflow and the chat gates in `docs/chat.md` before commit/push.
Use `feat: add persistent AI chat and provider integration` for Milestone 1C.
Never proceed to Milestone 2 automatically.

Use concise, descriptive messages, for example:

- `chore: establish and verify ALC development foundation`
- `feat(auth): implement secure user authentication`
- `feat(chat): implement persistent AI conversations`
- `feat(memory): implement semantic long-term memory`
- `feat(voice): implement voice conversation pipeline`
- `feat(journal): add AI-assisted journaling`
- `feat(goals): implement personalized goal management`
- `fix(memory): correct retrieval relevance ranking`

Keep GitHub synchronized with successfully completed development milestones.
