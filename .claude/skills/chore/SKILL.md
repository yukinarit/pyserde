---
name: chore
description: Do routine maintenance for pyserde. Rebase the maintainer's and Dependabot's PRs that have conflicts, try to resolve open security alerts, and review new PRs with the review skill. Use when the user asks to run chores or maintenance for pyserde, or from a /loop.
---

# pyserde chores

Do these steps in order:

1. Get ready.
2. Fix conflicts in the maintainer's and Dependabot's PRs.
3. Resolve security alerts.
4. Review new PRs.
5. Write a summary.

Do step 2 before step 4, so the reviews see the rebased PRs.

The repo is `yukinarit/pyserde`. Write PR comments, commit messages and PR descriptions in simple English, as in the review skill.

## 1. Get ready

- Find the account to write with. Some accounts can't write to public repos (for example Enterprise Managed User accounts). Check each account in `gh auth status`:

  ```
  gh api repos/yukinarit/pyserde --jq .permissions
  ```

  Use an account where `push` is `true` for every write: comments, labels, pushes and PRs. Switch to it only for the write command, then switch back to the account that was active before, in one command:

  ```
  gh auth switch --user <account> && <write command>; gh auth switch --user <previous-account>
  ```

  If no account can write, do only the read-only parts and say so in the summary.
- "The maintainer" is the repo owner, `yukinarit`. "The maintainer's PRs" are PRs whose author login is `yukinarit`.
- Do all git work in a git worktree in the scratchpad, never in the user's checkout. Remove each worktree when you are done. `uv run` can change `uv.lock`. If a PR doesn't need that change, restore the file with `git checkout -- uv.lock`.

## 2. Fix conflicts

List the open PRs:

```
gh pr list --repo yukinarit/pyserde --state open --json number,title,author,headRefName,isCrossRepository,mergeable,mergeStateStatus,isDraft
```

`mergeable` can be `UNKNOWN` just after a change on `main`. Ask again with `gh pr view <n> --json mergeable,mergeStateStatus`. Handle only PRs where `mergeable` is `CONFLICTING`, and only from these authors:

- `app/dependabot`
- the maintainer (`yukinarit`), and only if `isCrossRepository` is `false` (the branch is in this repo)

Skip conflicts in other people's PRs. Don't push to their branches. List them in the summary.

### Dependabot PRs

Don't push to a Dependabot branch. Dependabot stops updating a branch that someone else pushed to. Ask Dependabot instead:

1. Read the comments: `gh pr view <n> --comments`.
2. If nobody asked for a rebase in the last 24 hours, comment `@dependabot rebase`.
3. If a rebase was asked for more than 24 hours ago and the PR still has a conflict, comment `@dependabot recreate`.
4. If a recreate was asked for and the PR still has a conflict, don't comment again. Report it.

### The maintainer's PRs

1. Check out the branch in a worktree:

   ```
   git fetch origin main <branch>
   git worktree add -B <branch> <dir> origin/<branch>
   ```

   Note the head SHA (`git rev-parse HEAD`). You need it for the push.
2. Rebase on `main`: `git rebase origin/main`.
3. If a commit stops with a conflict, decide:
   - **The commit is already on `main`.** A PR that was squash-merged into `main` can still have its old commits in a later PR's branch. Example: #840 was built on the branch of #835. #835 was squash-merged as "Support NewType over container types (#835)", so its old commit conflicted. Check `git log origin/main --oneline` for a commit with the same subject and a `(#N)` suffix, and compare the changes. If it is the same change, run `git rebase --skip`.
   - **Only `uv.lock` has a conflict.** Take the version from `main` with `git checkout --ours uv.lock`. (In a rebase, "ours" is `main`, and "theirs" is the PR commit being replayed.) Then run `uv lock`, `git add uv.lock`, and `git rebase --continue`.
   - **A simple conflict** where both sides are clear and you can keep both. For example, both sides add a new test at the end of the same file, or add imports to the same list. Keep both changes and continue.
   - **Anything else.** Run `git rebase --abort`. Don't guess. Report the PR and the files with conflicts in the summary.
4. After a successful rebase, run `make fmt`, `make check` and `make test`. If `examples/` changed, also run `make examples`. If a check fails, don't push. Report it.
5. Push with the head SHA from step 1, so you never overwrite a push you didn't see:

   ```
   git push --force-with-lease=<branch>:<old-sha> origin HEAD:<branch>
   ```

   Never use plain `--force`.
6. If the PR description says something that is no longer true, update it with `gh pr edit <n> --body-file <file>`. For example: "This branch is based on #835. Please merge #835 first."
7. Check the PR again: `gh pr view <n> --json mergeable,mergeStateStatus`.

## 3. Resolve security alerts

Read the alerts with an account that can write. The URLs are the same ones that https://github.com/yukinarit/pyserde/security shows:

| Kind | Command | If it fails |
|---|---|---|
| Dependabot alerts | `gh api "repos/yukinarit/pyserde/dependabot/alerts?state=open" --paginate` | |
| Code scanning | `gh api "repos/yukinarit/pyserde/code-scanning/alerts?state=open" --paginate` | HTTP 404 "no analysis found" means code scanning is not set up. Say so in the summary. |
| Secret scanning | `gh api "repos/yukinarit/pyserde/secret-scanning/alerts?state=open" --paginate` | HTTP 404 "Secret scanning is disabled" means it is off. Say so in the summary. |
| Repository advisories | `gh api "repos/yukinarit/pyserde/security-advisories?state=triage"` and `?state=draft` | |

Never dismiss or close an alert. That is the maintainer's decision.

### Dependabot alerts

For each open alert, read `dependency.package.name`, `dependency.manifest_path`, `dependency.scope`, `security_advisory.ghsa_id`, `security_advisory.severity` and `security_vulnerability.first_patched_version.identifier`.

1. Look for an open PR that already fixes it: `gh pr list --repo yukinarit/pyserde --state open --search "<package> in:title"`. If there is one, don't make another. Step 4 reviews it, and the review skill merges a Dependabot PR when all checks pass.
2. If there is no fix yet, make one in a worktree on a new branch from `main`, named `security/<package>-<patched-version>`:
   - If `pyproject.toml` (or the `pyproject.toml` in `manifest_path`, like `bench/`) names the package directly, and its version range doesn't allow the patched version, change the range to allow it. Then run `uv lock`.
   - If the package is not named directly (a transitive dependency), run `uv lock --upgrade-package <package>`.
   - Check that `uv.lock` now has the patched version or newer, and that `uv lock --check` passes.
   - If the patched version can't be used (for example, it needs a newer Python than pyserde supports, or it conflicts with another dependency), don't force it. Report it.
3. Run `make check` and `make test`. If the package is part of an extra (`orjson`, `sqlalchemy`, `numpy`), also run `uv sync --extra <extra>` and `make test`, then `uv sync`.
4. Commit, push, and open a PR with the label `build`. In the description, name the package, the old and new versions, and the advisory ID (`GHSA-...`). A Dependabot advisory is already public, so naming it is fine.
5. Don't merge the PR. GitHub closes the alert by itself when the fix reaches `main`.

### Code scanning alerts

Read the rule, the severity and the location of each alert. Decide if it is a real problem.

- If it is a real problem in a workflow or a config file (for example, missing `permissions:` in `.github/workflows/`), fix it on a branch, run the checks, and open a PR.
- If it is a real problem in library code (`serde/`) with severity `high` or `critical`, don't open a public PR. A public PR tells everyone about the problem before a fix is released. Make the fix on a local branch, run the checks, and tell the user. The user may want to fix it in a private security advisory.
- If it is not a real problem, don't change anything. Explain why in the summary, so the maintainer can dismiss it.

### Secret scanning alerts

Never show the secret, not even part of it. Report the secret type, the file and the line. Only the user can fix this: they must revoke and rotate the secret. Then the alert can be closed.

### Repository advisories

These are private. Report the number of advisories and their titles to the user only. Never mention them in a PR, a comment or a commit.

## 4. Review new PRs

List the open PRs again (step 2 may have changed them). For each PR, find:

- the date of its last commit: `gh pr view <n> --json commits --jq '.commits[-1].committedDate'`
- the date of the last comment that starts with `## Automated review`
- if it is a Dependabot PR, whether it already has an approval

Skip a PR if:

- it is a draft,
- its last commit is more than 30 days old (old backlog; the maintainer reviews these when they get new commits),
- it has an `## Automated review` comment that is newer than its last commit,
- it is a Dependabot PR that already has an approval,
- step 2 rebased it in this run, it already had an automated review, and the rebase changed nothing except skipping commits that are on `main` or updating `uv.lock`.

Review each remaining PR, one at a time, with the review skill: call the Skill tool with skill `review` and the PR URL as args. Follow that skill to the end, including the comment, the label, and the Dependabot merge.

## 5. Write a summary

End with a short summary in your reply, in this order:

1. **Needs you:** things only the user can do. Examples: a conflict you could not fix, a secret to rotate, a high-severity code scanning fix that should not be public, a security fix that needs a decision, an account without access.
2. **Conflicts:** each PR and what you did (rebased and pushed, asked Dependabot, skipped and why).
3. **Security:** each alert and what you did, or "no open alerts". Say which kinds of scanning are not turned on.
4. **Reviews:** each PR you reviewed, the label, and the comment URL. Also each merge.

If nothing changed since the last run, say so in one line.

## Rules

- Merge PRs only through the review skill's Dependabot step. Never merge any other PR.
- Never use "request changes", and never approve a PR outside the review skill's Dependabot step.
- Never push to a Dependabot branch or to a branch in a fork.
- Never use plain `git push --force`.
- Never dismiss or close a security alert.
- Don't commit `uv.lock` changes that the task doesn't need.
