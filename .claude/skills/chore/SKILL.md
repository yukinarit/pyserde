---
name: chore
description: Do routine maintenance for pyserde. Rebase the maintainer's and Dependabot's PRs that have conflicts, try to resolve open security alerts, review new and updated PRs with the review skill, and open a PR that adds missing tests. Use when the user asks to run chores or maintenance for pyserde, or from a /loop.
---

# pyserde chores

Do these steps in order:

1. Get ready.
2. Fix conflicts in the maintainer's and Dependabot's PRs.
3. Resolve security alerts.
4. Review new and updated PRs.
5. Add missing tests.
6. Write a summary.

Do step 2 before step 4, so the reviews see the rebased PRs.

A run can stop in the middle: the network goes down, the computer sleeps, or the session ends. The next run must go on from where the last one stopped. See "Resume after a stop" below.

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
- Check that GitHub can be reached, and read the state file. See the next section.

## Resume after a stop

### Check the network first

Run `gh api rate_limit --jq .rate.remaining` before anything else.

- If it fails with a network error (for example "could not resolve host", "connection refused", or a timeout), you are offline. Don't do any step. Write one line: "Offline. The next run will go on." and stop. Don't change the state file.
- If it fails with "HTTP 401", the login has expired. Put it under **Needs you** and stop.
- If fewer than 200 requests are left, stop and say when the limit resets (`.rate.reset`).

### The state file

Keep the progress of a run in `chore-state.json` in the repo's git folder: `$(git rev-parse --git-common-dir)/chore-state.json`. It is not in the working tree, so git never commits it. It also stays after a reboot or a new session, while the scratchpad does not.

```json
{
  "started_at": "2026-12-06T17:30:00Z",
  "finished": false,
  "step": 4,
  "done": ["conflicts", "security", "review:843", "review:842"],
  "current": "review:841",
  "notes": ["#832, #819 and #660 have conflicts, but they are from forks."]
}
```

- `done` lists the finished items. Use `conflicts`, `security` and `tests` for steps 2, 3 and 5, and `rebase:<n>`, `security:<package>` and `review:<n>` for single PRs and alerts.
- `current` is the item you are working on. Write it before you start the item.
- `notes` keeps what you need for the summary, so the summary can cover the whole run.

Update the file after each item. Write the whole file again each time, with a `.tmp` file and `mv`, so a stop never leaves half a file.

### At the start of a run

1. If there is no state file, or `finished` is `true`, start a new run. Write a new file with `finished: false`.
2. If `finished` is `false` and `started_at` is less than 24 hours ago, resume:
   - Say "Resuming the run from <started_at>".
   - Clean up: run `git worktree prune`, and remove any worktree and `pr-<n>` branch that the stopped run left. List them with `git worktree list` and `git branch --list 'pr-*'`.
   - Skip every item in `done`.
   - Do the `current` item again from its start. Check what already happened first (see below).
3. If `finished` is `false` and `started_at` is 24 hours ago or more, the state is too old. Clean up as above, add "The last run stopped and was not resumed: <current>" to the summary, and start a new run.

### Do an item again safely

The stopped item may have done part of its work. Before each write, check if it already happened:

| Item | Check first |
|---|---|
| Rebase and push | Compare the PR head (`gh pr view <n> --json headRefOid`) with the old SHA. If it changed and the PR is `MERGEABLE`, the push already happened. |
| `@dependabot rebase` or `recreate` | Read the comments. Don't ask again within 24 hours. |
| Security fix PR | Look for the branch `security/<package>-<version>` and its PR. If the branch exists but has no PR, open the PR. |
| Review comment | The review skill reads the `reviewed-sha` in its last review. If it is the same as the PR head, the review was already posted, and the skill stops. |
| Missing tests PR | Look for the branch `chore/tests-<topic>` and its PR. If the branch exists but has no PR, open the PR. |
| Label | Adding a label twice does nothing. |
| Dependabot approve and merge | Check `gh pr view <n> --json state,reviewDecision` first. Don't approve or merge twice. |

### If the network goes down during a run

If a command fails with a network error in the middle of a run:

1. Don't report the failure as a result. For example, don't say a check failed or a PR has no comments.
2. Leave `current` as it is, so the next run does it again.
3. Stop the run. Write "Paused: offline at <item>. The next run will go on." Don't write the full summary.

The next `/loop` run reads the state file and goes on. Mark the run `finished: true` only after you write the summary in step 6.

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

## 4. Review new and updated PRs

Review PRs that have no automated review yet, and PRs that got new commits since their last automated review.

List the open PRs again (step 2 may have changed them), with their head commits:

```
gh pr list --repo yukinarit/pyserde --state open --json number,author,isDraft,headRefOid
```

For each PR, find:

- the date of its last commit: `gh pr view <n> --json commits --jq '.commits[-1].committedDate'`
- the last comment that starts with `## Automated review`, and the SHA in its hidden `<!-- reviewed-sha: <sha> -->` line. Use the command in "Check for an earlier review" in step 1 of the review skill.
- if it is a Dependabot PR, whether it already has an approval

A PR **was updated** if the `reviewed-sha` is not the same as `headRefOid`. This also catches a force push or a rebase, which can keep old commit dates. For an old review with no `reviewed-sha` line, compare dates instead: the PR was updated if its last commit is newer than the comment's `updated_at`. Use `updated_at`, not `created_at`: older reviews were edited in place after an update.

Skip a PR if:

- it is a draft,
- its last commit is more than 30 days old (old backlog; the maintainer reviews these when they get new commits),
- it has an automated review and was not updated since,
- it is a Dependabot PR that already has an approval,
- step 2 rebased it in this run, it already had an automated review, and the rebase changed nothing except skipping commits that are on `main` or updating `uv.lock`.

Review each remaining PR, one at a time, with the review skill: call the Skill tool with skill `review` and the PR URL as args. Follow that skill to the end, including the comment, the label, and the Dependabot merge. For an updated PR, the review skill posts a **new** comment, with the time and the commit under its heading and a "Changes since the last review" section. It never edits the earlier review, so each update of the PR gets its own review.

## 5. Add missing tests

Find code in `serde/` that no test covers, write tests for it, and open a PR. Make **one** small PR per run at most.

### When to skip

List the PRs this step made before:

```
gh pr list --repo yukinarit/pyserde --state all --limit 200 --json number,title,headRefName,state,createdAt \
  --jq '.[] | select(.headRefName | startswith("chore/tests-"))'
```

Skip this step, and say why in the summary, if:

- one of them is still open. Wait until the maintainer merges or closes it, so the PRs don't pile up.
- one of them was made in the last 24 hours, open or not.

### Find the gaps

Use two sources, in this order:

1. **Missing tests from earlier reviews.** Read the "Missing tests" section of the `## Automated review` comments on PRs merged into `main` in the last 30 days:

   ```
   gh pr list --repo yukinarit/pyserde --state merged --search "merged:>=<date 30 days ago>" --json number,title
   ```

   Check that each gap is still open on `main`: search `tests/` for it. A later PR may have added the test.
2. **Coverage.** In a worktree on `origin/main`, run:

   ```
   uv run --with pytest-cov pytest tests -q -nauto -p no:cacheprovider --cov=serde --cov-report=json:<scratchpad>/cov.json
   ```

   `--with` adds `pytest-cov` only for this run. It doesn't add it to `pyproject.toml`, but it can change `uv.lock`, so restore it with `git checkout -- uv.lock`. Then read `files.<file>.missing_lines` in the JSON, and read the code at those lines.

   Some lines run only with an extra or a tool that the default run doesn't have. These are not gaps:
   - `serde/sqlalchemy.py`, and code for orjson in `serde/json.py`: run with `uv sync --extra sqlalchemy` or `--extra orjson` to check them, then `uv sync`.
   - `serde/numpy.py`: needs `numpy`. Tests in `tests/test_numpy.py` skip without it.
   - `serde/inspect.py`: a command-line tool for debugging.
   - `if TYPE_CHECKING:` blocks, `sys.version_info` branches for other Python versions, and `raise NotImplementedError`.

Pick **one** topic: one function, one option, or one type. Pick the gap where a bug would hurt users most. A gap from a review is better than a line from coverage, because a person already thought it matters. Examples of good topics: "errors from `deserialize_numbers`", "`Optional` NewType at the top level", "`skip_if` with `rename_all`".

Before you start, check the list above for a closed PR with the same topic. If the maintainer closed one without a merge, don't make it again. Pick another topic.

### Write the tests

1. Make a worktree on a new branch from `origin/main`: `chore/tests-<topic>`, with a short topic like `opt-newtype`.
2. Write the tests. Follow the "Testing Rules" in `CLAUDE.md`, and put them in the file from the table in step 4 of the review skill. In short:
   - Round trips over the format lists in `tests/common.py` (`all_formats` and others), not only JSON.
   - Also the related cases: `Optional`, `flatten`, `rename_all`, nested and generic classes, if they apply.
   - An error case needs `pytest.raises(SerdeError, ...)`.
   - Tests for a Python version or an extra need `pytest.mark.skipif` or `pytest.importorskip`.
   - Change only `tests/`. Don't change `serde/`.
3. Check that the tests really test the gap. Run coverage again: the missing lines must be covered now. For a gap from a review, break the code on purpose for a moment (for example, remove the check), and check that the new test fails. Then undo it.
4. Run `make fmt`, `make check` and `make test`. If you changed tests for an extra, also run `make test` with that extra.

### If a new test fails on `main`

Then you found a bug, not a missing test.

- Don't change the test so it passes. Don't use `xfail` or `skip` to hide it. A test must not lock in a bug (`CLAUDE.md`).
- If the bug lets bad input do harm (for example, it skips a check, runs slow on some input, or uses too much memory), it can be a security problem. Don't put it in a public PR, issue or commit. Report it to the user under **Needs you**.
- If not, don't open the tests PR for this topic. Report the bug to the user with a short example and its real output, under **Needs you**. The user decides if it becomes an issue.

### Open the PR

1. Commit with a message like `Add tests for <topic>`.
2. Push the branch and open a PR with the label `test`. In the description, say:
   - which gap the tests cover, and where it came from: a link to the review comment, or "coverage of `serde/de.py` lines 123 to 130".
   - what the tests check, in a short list.
   - that they pass on `main`, and how you checked that they would catch a bug (step 3 above).
3. Don't review your own PR in this run. Don't merge it. The next run's step 4 reviews it.

## 6. Write a summary

End with a short summary in your reply, in this order:

1. **Needs you:** things only the user can do. Examples: a conflict you could not fix, a secret to rotate, a high-severity code scanning fix that should not be public, a security fix that needs a decision, an account without access.
2. **Conflicts:** each PR and what you did (rebased and pushed, asked Dependabot, skipped and why).
3. **Security:** each alert and what you did, or "no open alerts". Say which kinds of scanning are not turned on.
4. **Reviews:** each PR you reviewed, the label, and the comment URL. Say if it was a new review or a re-review of an updated PR. Also each merge.
5. **Tests:** the PR you opened and its topic, or why you skipped this step.

If nothing changed since the last run, say so in one line.

If this run resumed a stopped run, include the items from `notes` in the state file, so the summary covers the whole run.

Then set `finished` to `true` in the state file.

## Rules

- Merge PRs only through the review skill's Dependabot step. Never merge any other PR.
- Never use "request changes", and never approve a PR outside the review skill's Dependabot step.
- Never push to a Dependabot branch or to a branch in a fork.
- Never use plain `git push --force`.
- Never dismiss or close a security alert.
- Don't commit `uv.lock` changes that the task doesn't need.
- Don't change `serde/` in a tests PR. Open at most one tests PR per run.
