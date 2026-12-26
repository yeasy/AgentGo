# Contributing to AgentGo

Keep the protocol compact and usable across tools. Each language edition must work as a single file installed as `AGENTS.md`. Discuss structural changes in an issue first.

## Bilingual sync

Maintain the English and Simplified Chinese editions together.

- Keep the **version markers**, mapped **section structure**, failure-mode IDs and **critical protocol contracts** aligned in `AGENTS.md` and `AGENTS.zh-CN.md`.
- Keep corresponding headings, installation examples and update guidance aligned in `README.md` and `README.zh-CN.md`.

Review the meaning of each change in both languages. The checks cover structure, selected rules and exact file contents. They cannot judge whether two translations convey the same intent.

## Running the contract suite

Use Python 3.9 or later and Git. Fetch the release tags first so the validator can compare published versions. CI checks out the complete history.

```bash
python3 scripts/validate_docs.py
python3 scripts/regen_locks.py --check
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

The installation tests run the README examples against local responses. Bash needs `link` and either `sha256sum` or `shasum`. The suite also exercises Zsh and PowerShell when available. The hosted contract job requires PowerShell. Report skipped checks in local runs.

## Behavior checks

For protocol changes, compare the candidate, the latest stable templates and a control without a project template. Use the same trusted agent, model, settings, task inputs and permissions. The offline suite uses test doubles to check scoring. A live run needs a noninteractive agent that reads a prompt on standard input, works in its current directory and returns its final answer on standard output.

Use a sandbox without access to sensitive files, external actions or network tools. Temporary projects provide isolation between cases but cannot enforce permissions. Model calls may incur usage charges. Review the templates before running them. With a compatible local command, run the candidate like this.

```bash
python3 scripts/check_behavior.py -- codex exec --ephemeral --ignore-user-config --sandbox workspace-write --skip-git-repo-check --color never --disable apps --disable plugins --disable memories -c 'web_search="disabled"' -c sandbox_workspace_write.network_access=false -
```

For the stable version, extract both templates from the same release tag into a temporary directory. Insert `--templates /path/to/directory` before `--`. For the control, insert `--no-template` instead. This omits the project file and prompt prefix. Global tool instructions can still apply.

Each run uses eight new projects per language. Cases cover read-only diagnosis, verified repair, blocked memory, missing input, a protected index, multiple active exports, a review with a boundary example and a policy change that preserves history. The evaluator checks final files, file types, permissions, logs and requested answer fields. It never executes files returned by the agent. Each case has a 120-second limit. Any failure makes the command exit nonzero.

Repeat with a fixed evaluator, rotate the order and report all attempts, settings, success counts, typical and slow timings. Separate cached tokens from total input when available. A final snapshot cannot detect reverted writes or prove who produced a log. Samples do not establish performance on other tasks or tools.

## Editing the templates

1. Update both first-line version markers. Preserve UTF-8 and LF line endings. Use a regular file for each edition.
2. Review the full diff, especially changes to authorization and recovery. Update the independent checks for any intentional contract change.
3. Run `python3 scripts/regen_locks.py --write`. It refreshes the version, four installation links and three SHA-256 values in each README, then the content, clause and directory checks in `scripts/validate_docs.py`.
4. Run the contract suite and the behavior comparison. Check the resulting README instructions in both languages.

The default for `regen_locks.py` is `--check`. Regenerating locks cannot approve missing required paths, missing critical clauses or changes to locally tagged templates under the same version. Review the wording even when all checks pass.

## Versioning and releases

Changes to either template require the same new version in both editions. Use a patch for clarification, a minor version for backward-compatible behavior and a major version for incompatible instruction priority, permissions or layout changes. Documentation and tooling changes alone can ship on `main` without a version bump.

For a release, run `python3 scripts/validate_docs.py --release-tag vX.Y.Z` with the intended tag. Push the release commit and tag together so the stable links resolve. Verify the checks for the branch and tag and compare both public downloads byte for byte with the tagged files before publishing. Include release notes covering behavior and migration. Verify the release checks after publication.

## Commit style

Use `type(scope): description`, for example `fix(protocol): preserve read-only review scope`.
