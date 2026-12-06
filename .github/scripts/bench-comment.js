// Posts the benchmark report to a PR, or updates the comment from an earlier run.
// Used by .github/workflows/bench.yml and bench-comment.yml with actions/github-script.
const fs = require("fs");

const MARKER = "<!-- pyserde-benchmark -->";

module.exports = async ({ github, context, core, dir, headSha }) => {
  const prNumber = fs.readFileSync(`${dir}/pr_number`, "utf8").trim();
  if (!/^[0-9]+$/.test(prNumber)) {
    core.setFailed(`Bad PR number: ${prNumber}`);
    return;
  }
  const issue_number = Number(prNumber);

  // The report must be for the PR's current commit.
  const { data: pr } = await github.rest.pulls.get({ ...context.repo, pull_number: issue_number });
  if (pr.head.sha !== headSha) {
    // For example, the PR got a new commit. Its own run posts the result.
    core.notice(`PR #${issue_number} is not at ${headSha}. Skipping.`);
    return;
  }

  let body = fs.readFileSync(`${dir}/comment.md`, "utf8").slice(0, 60000);
  if (!body.startsWith(MARKER)) body = `${MARKER}\n${body}`;

  const comments = await github.paginate(github.rest.issues.listComments, {
    ...context.repo,
    issue_number,
  });
  const old = comments.find((c) => c.user.type === "Bot" && c.body.startsWith(MARKER));
  if (old) {
    await github.rest.issues.updateComment({ ...context.repo, comment_id: old.id, body });
  } else {
    await github.rest.issues.createComment({ ...context.repo, issue_number, body });
  }
};
