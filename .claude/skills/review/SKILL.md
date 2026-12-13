---
name: review
description: Review a pyserde change (the current branch, or a PR number or URL). Find out what the PR does and add a label, check CI, find missing tests, find bugs, and post the review as a PR comment. When the PR has new commits since the last automated review, review it again and say what changed. Approve and merge Dependabot PRs when all checks pass. Use when the user asks to review or re-review a branch or PR in pyserde, check CI, or check tests for a change.
---

# pyserde review

Do these steps in order:

1. Find what to review.
2. Find out what the PR does, and add a label.
3. Check CI.
4. Find missing tests.
5. Look for bugs, and diff the generated code.
6. Write one report.
7. Post the report on the PR.
8. For a Dependabot PR: approve and merge it if all checks pass.

Write the report in simple English. Use short sentences and common words. Many readers are not native English speakers.

## 1. Find what to review

- If the user gives a PR number or URL, use it: `gh pr view <n> --json number,headRefName,baseRefName,title,url,author`
- If not, use the current branch. Find its PR with `gh pr view --json number,url,headRefName`. There may be no PR.
- Get the diff:
  - For a PR: `gh pr diff <n>`
  - For a local branch: `git diff main...HEAD`, and `git diff HEAD` for changes that are not committed yet.
- List the changed files with `--name-only`. Group them: `serde/`, `tests/`, `examples/`, `docs/`, and config (`.github/`, `pyproject.toml`, `uv.lock`, `.pre-commit-config.yaml`).
- For a PR, get the head commit: `gh pr view <n> --json headRefOid`. Then check for an earlier review (see below).

### Check for an earlier review

Find the last automated review on the PR:

```
gh api repos/yukinarit/pyserde/issues/<n>/comments --paginate \
  --jq '.[] | select(.body | startswith("## Automated review"))
        | {id, html_url, created_at, sha: (.body | capture("reviewed-sha: (?<s>[0-9a-f]+)").s? // null)}' \
  | tail -1
```

(`--paginate` runs the `--jq` filter on each page, so take the last line with `tail -1`.) Each review ends with a hidden line `<!-- reviewed-sha: <sha> -->`, the head commit it reviewed (see step 7). `sha` is that SHA, or `null` for an old review without the line. Read the whole comment with `gh api repos/yukinarit/pyserde/issues/comments/<id> --jq .body`.

- **No earlier review.** Do a normal review.
- **Same SHA as the head now.** The PR has not changed. If the user asked for a review again (for example, after this skill changed), do a full review and update that comment in step 7. If this skill was called by another skill, like `chore`, write "No new commits since the last review: <comment URL>" and stop.
- **A different SHA.** The PR was updated. Do a full review, so the report still makes sense alone. Also find what changed since the last review:
  1. Fetch the old commit: `git fetch origin <old-sha>`. GitHub keeps it even after a force push. If the fetch fails, skip this part and say so in the report.
  2. If the old commit is in the new branch (`git merge-base --is-ancestor <old-sha> pr-<n>`), the author added commits. Use `git diff <old-sha> pr-<n>`.
  3. If not, the branch was rebased or force pushed. Compare the two versions of the PR, so changes on `main` don't show up as PR changes:
     ```
     git range-diff $(git merge-base origin/main <old-sha>)..<old-sha> $(git merge-base origin/main pr-<n>)..pr-<n>
     ```
  4. Go through the "Missing tests" and "Issues" of the last review. For each one, decide: fixed, still open, or no longer applies. Check it in the code. Don't trust the commit message.
  5. Put the result in the "Changes since the last review" section of the report (step 6).
- **An old review with no `reviewed-sha` line.** You can't know which commit it reviewed. If the last commit of the PR (`gh pr view <n> --json commits --jq '.commits[-1].committedDate'`) is newer than the comment's `created_at`, treat it as a different SHA: do a full review, and still check the items of the last review (point 4 above), but skip the diff (points 1 to 3). If not, treat it as the same SHA.

To run code from a PR, check it out in a git worktree in the scratchpad: `git fetch origin pull/<n>/head:pr-<n>` and then `git worktree add <dir> pr-<n>`. This keeps the user's branch as it is. Remove the worktree and the branch when you are done. `uv run` can change `uv.lock`. If it does, restore the file with `git checkout -- uv.lock`.

## 2. Find out what the PR does, and add a label

Read the PR title, the description, the linked issues, and the diff. Decide what the PR really does. The title can be wrong or too short, so trust the diff.

Write one or two sentences about it in simple English. Put them at the top of the report, in a "What this PR does" section. For a bug fix, the "What this PR fixes" section in step 6 replaces it.

Then pick the most fitting label. The labels decide the section in the release notes (`.github/release.yml`):

| Label | Use it when the PR |
|---|---|
| `bug` | fixes wrong behavior in `serde/` |
| `enhancement` | adds a feature or a new option, or supports a new type or Python version |
| `breaking-change` | changes behavior or API in a way that can break user code. Add it together with `bug` or `enhancement`. |
| `performance` | makes (de)serialization faster or use less memory, with no change in behavior |
| `refactoring` | changes code in `serde/` with no change in behavior |
| `test` | changes only `tests/` |
| `documentation` | changes only `docs/`, `README.md`, docstrings, or `CLAUDE.md` / `AGENTS.md` |
| `example` | changes only `examples/` |
| `ci` | changes `.github/workflows/`, or tools for agents like `.claude/` |
| `build` | changes dependencies, `pyproject.toml`, `uv.lock`, `Makefile`, or the build and release setup |
| `style` | changes only formatting |

Rules:

- Pick one main label: the one for the most important change. A bug fix with tests is `bug`, not `test`.
- Add `breaking-change` too if users must change their code. Explain why in the report.
- If the PR already has a label from the list above, keep it. If you think it is wrong, say so in the report, but don't change it.
- Don't add `ignore-for-release`, `duplicate`, `invalid`, or `wontfix`. Those are for the maintainer.
- For a Dependabot PR, add `build` if it has none of the labels above.

Add the label with `gh pr edit <n> --add-label <label>`. Only users with triage or write access to the repo can add labels (see "GitHub account" in step 7). If you can't, write the label you would pick in the report. In the report, say which label you picked and why, in one line.

If there is no PR, put the label you would pick in the report, and don't run `gh pr edit`.

## 3. Check CI

CI is in `.github/workflows/check.yml`. It runs on pull requests. The jobs are:

| Job | What it runs |
|---|---|
| `Check Python 3.11 … 3.15` | `make test` three times: default, `--extra orjson`, and `--extra sqlalchemy`. `make examples` runs only on the newest Python. |
| `Check formatting` | `make check-format` (trailing whitespace, end of file, black) |
| `Lint` | `make lint` (ruff) |
| `Type check` | `make typecheck` (pyright and mypy) |

Steps:

1. If there is a PR, run `gh pr checks <n>`. For each failed check:
   - Find the run ID: `gh run list --branch <branch> --limit 5`
   - Read the error: `gh run view <run-id> --log-failed | tail -100`
   - Note the job, the Python version, the extra (default, orjson, or sqlalchemy), and the first real error.
2. For each failure, decide which kind it is:
   - This change caused it.
   - It also fails on `main`. Check with `gh run list --branch main --limit 3`.
   - It is flaky or an infrastructure problem, like a network error or a bug in the Python 3.15 pre-release.
3. CI may not run at all. If there is no PR, the checks are still pending, or the runs say `action_required`, say so. (`action_required` means a PR from a fork is waiting for a maintainer to approve the workflow.) Then run the same checks locally:
   - `make test`
   - `make check`
   - If the change touches orjson or sqlalchemy code, also run `uv sync --extra orjson` (or `--extra sqlalchemy`) and `make test`. Then run `uv sync` to go back to the default.
   - Don't run every Python version locally unless the user asks.
4. If `examples/` changed, run `make examples`. Check that `examples/runner.py` lists every new or renamed example, and no removed ones.

If `gh` is not logged in, tell the user to run `! gh auth login`. Then go on with the local checks.

## 4. Find missing tests

For each change in behavior in `serde/`, check that a test covers it. Read the changed functions. Then search `tests/` for the new names, options, and types.

Where tests for each module are:

| Source | Tests |
|---|---|
| `serde/core.py` (field attributes, `field()`, type resolution, `@serde` options) | `tests/test_core.py`, `tests/test_basics.py`, `tests/test_custom.py`, `tests/test_flatten.py`, `tests/test_skip_serializing_deserializing.py`, `tests/test_transparent.py` |
| `serde/se.py` | `tests/test_se.py`, and round-trip tests in `tests/test_basics.py` |
| `serde/de.py` | `tests/test_de.py`, and round-trip tests in `tests/test_basics.py` |
| `serde/compat.py` (type inspection) | `tests/test_compat.py`, `tests/test_typing.py`, `tests/test_type_alias.py`, `tests/test_lazy_type_evaluation.py`, `tests/test_pep649.py` |
| Union, Literal, type checks | `tests/test_union.py`, `tests/test_literal.py`, `tests/test_type_check.py`, `tests/test_beartype.py` |
| Collections | `tests/test_sequence.py`, `tests/test_mapping.py`, `tests/test_set_abc.py`, `tests/test_deque.py`, `tests/test_counter.py` |
| `serde/json.py`, `toml.py`, `yaml.py` | `tests/test_json.py`, `tests/test_toml.py`, `tests/test_yaml.py` |
| `serde/numpy.py` | `tests/test_numpy.py` |
| `serde/sqlalchemy.py` | `tests/test_sqlalchemy.py` (runs only with the `sqlalchemy` extra) |
| Old custom (de)serializer API | `tests/test_legacy_custom.py` |

Look for these gaps:

- **All formats.** Round-trip tests should run over the format lists in `tests/common.py` (`all_formats`, `format_json`, `format_toml`, and others), not only `to_dict` and `from_dict`. Formats are different. TOML can't store `None`. Tuple formats work differently from dict formats. msgpack and pickle have their own code. A test for one format does not test the others.
- **Both directions.** A change in `se.py` usually needs a test in `de.py` too, and the other way around. Look for a round trip: `de(T, se(obj)) == obj`.
- **Every option value.** pyserde generates code, and many options change the generated code. Test each value of each option the change touches. Examples: `rename_all`, `skip_if`, `deny_unknown_fields`, `type_check` (strict, coerce, disabled), `transparent`, `flatten`, `reuse_instances`, `convert_sets`, `skip_none`.
- **Optional, Union, nested, generic.** Test support for a new type in each of these places: as a field, as `Optional[...]`, in a container, in a `Union`, and in a generic dataclass.
- **Errors.** Each new check or error needs a test with `pytest.raises(SerdeError, ...)` or the specific error.
- **orjson.** Some JSON behavior is different with orjson: dict keys that are not strings, numpy, datetime, and `option=`. A test for this must pass with both the standard json module and orjson.
- **Python versions.** Some features only work on some Python versions. Examples are code behind `sys.version_info` checks, PEP 695 `type` aliases, PEP 649 lazy annotations, and 3.14 or 3.15 behavior. Their tests need `pytest.mark.skipif` for older versions. CI runs Python 3.11 to 3.15.
- **Doctests.** `make test` runs `--doctest-modules serde`. Examples in public docstrings must still pass.
- **Examples and docs.** A new feature for users should usually get an example in `examples/` (added to `examples/runner.py`) and a note in `docs/`.

For each gap, give the source line (`serde/de.py:LINE`) and a short test sketch. Say which test file to use, which format list from `common.py` to use, and what to assert.

It helps to compare `main` and the PR. Write a small script, run it with the `serde/` code from each one, and show the results in a table.

## 5. Look for bugs

Read the diff for bugs. Focus on the parts that are special to pyserde:

- **Generated code in `se.py` and `de.py`:** names and string escaping in the generated source, names that leak from the scope, `Optional` and `None`, defaults and `default_factory`.
- **Type inspection in `compat.py` on every Python from 3.11 to 3.15:** differences in `get_origin` and `get_args`, `typing` and `collections.abc` aliases, `X | Y` (PEP 604), `TypeAliasType`, and forward references.
- **Caches and registries:** the class scope and the global custom (de)serializers. Look for wrong cache keys, and for data shared between classes by mistake.
- **Public API:** changes in `serde/__init__.py` that break user code without a deprecation step.
- **Speed:** slower hot paths in the generated `to_dict` and `from_dict`, like an extra `isinstance` check for each field or an import on each call.

Also check the project rules in `CLAUDE.md` and `AGENTS.md`. `examples/runner.py` must match the examples. Code must pass black, ruff, pyright, and mypy.

Before you report a bug, try to reproduce it with a small script. If you can't reproduce it, say so. Don't write "probably".

### Diff the generated code

If the PR changes `serde/`, compare the code that pyserde generates on `main` and on the PR. pyserde keeps the source of each generated function (`to_dict`, `from_dict`, `to_iter`, `from_iter`, and union functions) in the class scope. `gen_code.py` in this skill's folder prints it for a fixed set of sample classes: plain types, `Optional` and `Union`, containers, enums and other built-in types, field options, class options, tagging, and generics.

1. Copy the `serde/` code of each side to its own folder in the scratchpad:
   ```
   git archive origin/main serde | tar -x -C <scratchpad>/gen-main
   git archive pr-<n> serde | tar -x -C <scratchpad>/gen-pr
   ```
2. Run the script for each side, from the repo root, and diff the outputs:
   ```
   PYTHONPATH=<scratchpad>/gen-main uv run --no-sync python .claude/skills/review/gen_code.py > <scratchpad>/gen-main.py
   PYTHONPATH=<scratchpad>/gen-pr uv run --no-sync python .claude/skills/review/gen_code.py > <scratchpad>/gen-pr.py
   diff -u <scratchpad>/gen-main.py <scratchpad>/gen-pr.py
   ```
   - The script fixes `PYTHONHASHSEED`, so two runs of the same code give the same output. Any diff comes from the PR.
   - If the PR changes a type or an option that the samples don't use, write the classes it needs in a file and pass the file to the script on both sides: `gen_code.py <file.py>`. A class that fails on one side, such as a new option that `main` doesn't have, prints a `# !!!` line instead of its code.
3. Read the diff. Look for the bugs in the list above, and check that the diff matches what the PR says it does. A change in generated code that the PR doesn't explain is worth a note.
4. Put the diff in the report, in the "Generated code" section. If the diff is empty, write one line: "No change in the generated code."

## 6. Write one report

Put the most important things first.

If the PR fixes a bug, start with a "What this PR fixes" section. Explain it so a reader can understand it without reading the code:

- **The bug:** what went wrong for users, with a small code example. Show the input, the result before the fix, and the expected result.
- **The cause:** why it happened, with a link to the line.
- **The fix:** what the PR changes, and why that fixes it.
- **Scope:** other cases the fix also changes, like other formats, `Optional`, `flatten`, or other options. Check these on `main` and on the PR, and show the results in a table.

Don't only repeat the PR description. Reproduce the bug on `main` and confirm the fix on the PR. If you can't reproduce the bug, say so.

The example code must be short and complete, so a reader can copy it and run it. Run it yourself on `main` and on the PR, and paste the real output. Don't guess the output.

If this is a re-review (step 1), start with a "Changes since the last review" section. It tells readers who already read the last review what is new.

````
Reviewed at <YYYY-MM-DD HH:MM> UTC, on commit <head-sha, 7 chars>.

## Changes since the last review
(Only for a re-review.) Last review: <comment URL>, at <old-sha, 7 chars>, <its timestamp>. Now at <new-sha, 7 chars>.

<one or two sentences: what the new commits do>

| Item from the last review | Status |
|---|---|
| Missing test: serde/de.py:123 — <behavior> | ✅ added in tests/test_de.py |
| Issue: serde/se.py:45 — <bug> | ❌ still open |

New problems from the new commits are in "Missing tests" and "Issues" below, marked "(new)".

## What this PR does
(Not for bug fixes.) <one or two sentences>

Label: `<label>`. <one line: why>

## What this PR fixes
(Only for bug fixes. Put the label line at the end of this section.)

**The bug:** <one or two sentences: what users saw>

```python
from serde import serde, field, from_dict, to_dict

@serde
class Foo:
    a: int = field(rename="z", alias=["b"])

print(to_dict(Foo(1)))                 # {'z': 1}
print(from_dict(Foo, to_dict(Foo(1))))
```

- Before (main): `SerdeError: missing required field 'z' while deserializing Foo`
- After (this PR): `Foo(a=1)`

**The cause:** <why, with a link to the line>
**The fix:** <what changed>
**Scope:** <table of cases: main vs. this PR>

## CI
<✅ all passed | ❌ N failed | ⏳ pending | no PR>. For each failed job: the job name, the cause, and if this change caused it.

## Missing tests
1. serde/de.py:123 — <behavior> has no test. Add it to tests/test_de.py and run it over all_formats: <sketch>

## Issues
1. serde/se.py:45 — <bug>. Input that causes it: <input>

## Notes
Small things, and follow-ups for docs and examples.

## Generated code
(Only if the PR changes `serde/`.) <"No change in the generated code." | the diff, folded>

<details>
<summary>Generated code diff (main → this PR): N lines</summary>

```diff
<output of diff -u>
```

</details>
````

Keep the "Generated code" section last, and keep the diff folded in `<details>`, so the rest of the report stays short. A PR comment can hold at most 65,536 characters. If the diff is longer than about 50,000 characters, put only the first part in the comment, and say how many lines you left out.

(The example code in this template is from PR #831. Write a new example for each PR.)

## 7. Post the report on the PR

If you are reviewing a PR (the user gave a PR number or URL, or the current branch has an open PR), post the report as a PR comment:

1. Write the report to a file in the scratchpad. Start it with a `## Automated review` heading. Other skills find reviews by this heading, so don't change it. Put the time and the commit on the next line, so readers can tell the reviews on a PR apart:
   ```
   Reviewed at <YYYY-MM-DD HH:MM> UTC, on commit <head-sha, 7 chars>.
   ```
   Get the time with `date -u '+%Y-%m-%d %H:%M'`, just before you post. Make line references links to the PR's head commit, like `https://github.com/yukinarit/pyserde/blob/<head-sha>/serde/de.py#L123`. Get the SHA with `gh pr view <n> --json headRefOid`.
2. End the report with this hidden line, with the full head SHA that you reviewed:
   ```
   <!-- reviewed-sha: <head-sha> -->
   ```
   Check the head again just before you post. If it changed during the review, the PR got new commits. Review the new commits too before you post.
3. Post it. Use the earlier review that you found in step 1:
   - **No earlier review, or the head changed since it:** post a new comment with `gh pr comment <n> --body-file <file>`. Never edit the earlier review in this case: a new comment notifies the author, the old review stays as a record of the old commit, and the timestamp line tells them apart.
   - **Same head as the earlier review:** update that comment in place, with a new timestamp line. Use `gh pr comment <n> --edit-last --body-file <file>` if it is the last comment from the account you post with. If not, use `gh api -X PATCH repos/yukinarit/pyserde/issues/comments/<id> -F body=@<file>`. You can only edit your own comments. If the earlier review is from another account, post a new comment.
4. In your reply, give the comment URL and a short summary. For a re-review, also say what changed since the last review.

**GitHub account.** Anyone can comment on a PR. Adding labels, approving, and merging need access to the repo. Before you do these, check the access of the active `gh` account:

```
gh api repos/yukinarit/pyserde --jq .permissions
```

- `triage`, `push`, `maintain`, or `admin` is `true`: the account can add labels.
- `push`, `maintain`, or `admin` is `true`: the account can approve and merge.
- If the active account doesn't have the access, check the other accounts in `gh auth status`. Some accounts can't write to public repos, like Enterprise Managed User accounts. If another account that the user is logged in to has the access, switch to it for the write command only. Then switch back to the account that was active before. Do it all in one command:

  ```
  gh auth switch --user <account> && gh pr edit <n> --add-label <label>; gh auth switch --user <previous-account>
  ```

- If no account has the access, skip the step and say so in your reply.

Read-only commands (`gh pr view`, `gh pr diff`, `gh pr checks`, `gh run view`) work with any account.

## 8. Dependabot PRs: approve and merge when all checks pass

Check the PR author with `gh pr view <n> --json author`. If the login is `app/dependabot`, and an account can approve and merge (see "GitHub account" in step 7), do these steps after the review. If not, do a normal review only.

1. Check that the diff changes only dependency files: `pyproject.toml`, `uv.lock`, the lock or project files in `bench/`, or action versions in `.github/workflows/*.yml`. If it changes anything else, stop and report it. Don't merge.
2. Run `gh pr checks <n>`. Go on only if **every** check passed.
   - If a check is pending, report that and stop. Don't wait, and don't merge.
   - If a check failed, report it as in step 3 above. Don't merge.
   - If no checks ran (for example, a workflow is waiting for approval), treat it as not passed.
3. Check that the PR can be merged: `gh pr view <n> --json mergeable,mergeStateStatus`. `mergeable` must be `MERGEABLE`. `mergeStateStatus` must not be `BLOCKED`, `BEHIND`, or `DIRTY`. If it is `BEHIND`, post the comment `@dependabot rebase` and stop.
4. Approve: `gh pr review <n> --approve --body "All checks passed."`
5. Squash and merge, like the rest of the repo history: `gh pr merge <n> --squash --delete-branch`
   Run steps 4 and 5 with an account that can approve and merge (see "GitHub account" in step 7).
6. Report the result and the merged commit.

For a Dependabot PR, these steps replace the usual review comment. Post a comment only if you found problems.

## Rules

- If there is no PR, show the report only in your reply.
- Approve PRs only in step 8. Never use "request changes".
- Don't change files unless the user asks.
- If the user asks you to add the missing tests: write them, run `make fmt`, `make check`, and `make test`, and report the results.
