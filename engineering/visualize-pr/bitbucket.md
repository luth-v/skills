# Bitbucket

The exception: Bitbucket renders plain Markdown only (no Mermaid, no `[!TIP]`, no inline HTML), and its content goes to no personal host. The explainer carries every visual; the body stays readable text.

## Hero

The explainer link, first line of the body:

```markdown
**▶ [Open the visual explainer](<explainer link>)**

> **In one line:** <plain-English outcome, ≤ 25 words>
```

This replaces both the hero image and the `[!TIP]`.

## Summary richness

Tables, code blocks, and the text views from the Summary list in `SKILL.md`. Flows that would be Mermaid on GitHub become a call tree or a numbered sequence in the body, with the full diagram in the explainer. `<details>` does not render: the review-order, seen-not-acted-on, and reviewer-agents blocks become plain `###` sections.

## Assets

No gist, no hosted images, no marker `gist=` key. Screenshots and the motion graphic go inside the explainer (inline `data:` URIs or embedded SVG). A plain PR with screenshots publishes a bare evidence page instead (the images and their captions, nothing else) and links it under Evidence.

## Publisher

The installed canvas-style publisher skill for Bitbucket repos (the `artifacts` sibling that publishes to the Bitbucket org's own Share host): `publish --title "<repo> #<n>: <title>" <abs path>`, `edit <slug> <abs path>` on a re-run. When no such skill is installed, open the PR without the explainer (drop the hero link) and report it as skipped.

## PR commands

Use the `bitbucket` skill to find the PR for this branch, read its description (for the marker), create it, or update its title and description.

`bitbucket-api` refuses any cwd outside `~/Work/mkr/`, and a worktree may live under `$TMPDIR`, so run every call from the main checkout: `cd "$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")"`. `git push` from a linked worktree still picks up the mkr credentials, since `includeIf "gitdir:…/Work/mkr/"` matches the worktree's gitdir under the main repo's `.git/worktrees/`; confirm it on the first real run.

`--draft`: send `"draft": true` in the create body, then `GET` the PR and check that `draft` is `true`. Not a draft → report it as an error. An update omits `draft`.
