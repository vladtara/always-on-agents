# Repository Guidelines

## Project Structure

The repository tracks a short project introduction in `README.md`, the license in
`LICENSE`, and Python-related exclusions in `.gitignore`. There are no application
modules or test directories yet.

This checkout also contains untracked course materials in `docs/day1/` through
`docs/day6/`. Each directory groups a Ukrainian session outline (`info.txt`),
a transcript, and supporting PDFs. Check that materials are intended for
distribution before adding them to Git.

## Development and Validation

No build, local run command, test framework, or coverage threshold is configured.
For documentation changes, run these checks from the repository root.

- `git status --short --untracked-files=all` lists individual new files. Review
  the list for accidental additions such as `.DS_Store`.
- `git diff --cached --stat` shows which files you staged, including binary assets.
- `git diff --cached --check` flags whitespace errors in staged changes.

Preview edited Markdown and follow any changed links. For session updates,
compare the outline with the transcript and open each new PDF to verify that
it belongs to the correct day.

## Style and Naming

Use descriptive Markdown headings, short paragraphs, and backticks for paths
and commands. No formatter or linter is configured.

For new course materials, follow the `docs/dayN/` pattern without leading
zeros. Save `info.txt` as UTF-8. Start with `DD.MM | Session title` and use
an unindented en dash (`–`) for each topic. Preserve Ukrainian text and
speaker labels when correcting transcripts.

## Commits and Pull Requests

The only commit is `Initial commit`, so no message convention is established.
Use a short imperative subject such as `Clarify the day 3 memory overview`.
Stage specific paths with commands such as `git add README.md` to keep
unrelated materials out of the commit.

In the pull request, explain the change, identify affected sessions, and
summarize the checks you ran. Link a related issue if one exists. For a
replaced PDF, describe what changed so reviewers can assess the binary update.
