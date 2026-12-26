<h1 align="center">AgentGo</h1>

<p align="center">
  <strong>One AGENTS.md makes any project agent-ready.</strong>
</p>

<p align="center">
  <sub>Set the goal. The agent works through failures and verifies the result.</sub>
</p>

<p align="center">English | <a href="./README.zh-CN.md">简体中文</a></p>

<p align="center">
  <a href="#getting-started">Getting Started</a> •
  <a href="#compatibility">Compatibility</a> •
  <a href="#how-it-works">How It Works</a> •
  <a href="#faq">FAQ</a>
</p>

<p align="center">
  <a href="https://agents.md/"><img src="https://img.shields.io/badge/AGENTS.md-spec_compliant-brightgreen" alt="AGENTS.md spec"></a>
  <img src="https://img.shields.io/badge/Claude_Code-compatible-blueviolet?logo=anthropic" alt="Claude Code">
  <img src="https://img.shields.io/badge/Codex-compatible-blue?logo=openai" alt="Codex">
  <img src="https://img.shields.io/badge/Cursor-compatible-orange" alt="Cursor">
  <img src="https://img.shields.io/badge/Copilot-compatible-lightgrey?logo=github" alt="Copilot">
  <img src="https://img.shields.io/badge/Windsurf-compatible-teal" alt="Windsurf">
  <img src="https://img.shields.io/badge/Gemini_CLI-compatible-yellow?logo=google" alt="Gemini CLI">
  <img src="https://img.shields.io/github/license/yeasy/agentgo" alt="License">
</p>

---

## What It Solves

Describe the outcome you want. The [AgentGo protocol](https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.md) guides the agent from your request to a verified result. Ask for a diagnosis or review and it reports findings without changing your project. Ask for a fix and it checks the cause, repairs affected paths and tests the result. Pushing, publishing and deploying require explicit authorization.

Install one `AGENTS.md` in the project root. With permission and write access, the agent can keep reusable project knowledge in `.agents/`. If the tool blocks writes there, the agent tells you what it couldn't save and continues the authorized work.

---

## Getting Started

Choose one method in the project root. Each uses the current stable release (`v2.0.0`), checks the English file's SHA-256 digest and preserves any existing `AGENTS.md`. If the files differ, review the diff and the saved candidate before merging your rules.

**Paste this request into your agent.**

> Download https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.md to a temporary file. Verify SHA-256 `91c92e2b482dc77eea8b40fbf221855a7025adb5c8d79978124f7860097e5548`. If download or verification fails, discard this download and stop. Only if `./AGENTS.md` is absent, install without overwriting, verify the result, initialize the project and report memory access. Preserve existing files and links. If an existing regular file differs, show the diff and keep the download for review. Otherwise remove only this temporary download.

<details>
<summary><strong>macOS or Linux with Bash or Zsh</strong></summary>

Use `curl`, `link` and either `sha256sum` or `shasum` on a filesystem that supports hard links.

```bash
(
    candidate=$(mktemp ./AGENTS.md.XXXXXX) || exit 1
    trap 'rm -f "$candidate"' EXIT
    curl -fsSL --proto '=https' https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.md -o "$candidate" || exit 1
    if command -v sha256sum >/dev/null; then
        checksum=(sha256sum)
    else
        checksum=(shasum -a 256)
    fi
    printf '%s  %s\n' 91c92e2b482dc77eea8b40fbf221855a7025adb5c8d79978124f7860097e5548 "$candidate" | "${checksum[@]}" -c - || exit 1
    if [ -L AGENTS.md ] || { [ -e AGENTS.md ] && [ ! -f AGENTS.md ]; }; then
        echo 'AGENTS.md is a link or special file. Inspect it manually.' >&2
        exit 1
    elif [ ! -e AGENTS.md ]; then
        link "$candidate" AGENTS.md && echo 'Installed AGENTS.md'
    elif diff -u AGENTS.md "$candidate"; then
        echo 'AGENTS.md already matches'
    else
        [ "$?" = 1 ] || exit 1
        echo "Review $candidate"
        trap - EXIT
    fi
)
```

</details>

<details>
<summary><strong>Windows PowerShell 5.1 or later</strong></summary>

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $target = Join-Path $PWD 'AGENTS.md'
    $sha = '91c92e2b482dc77eea8b40fbf221855a7025adb5c8d79978124f7860097e5548'
    $candidate = (New-Item -ItemType File -Path "AGENTS.md.$([IO.Path]::GetRandomFileName())").FullName
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/yeasy/agentgo/v2.0.0/AGENTS.md' -OutFile $candidate
        if ((Get-FileHash -LiteralPath $candidate).Hash -ne $sha) { throw 'SHA-256 mismatch' }
        $old = Get-ChildItem -LiteralPath . -Force -Filter AGENTS.md
        if (!$old) {
            [IO.File]::Move($candidate, $target)
            $candidate = $null
            'Installed AGENTS.md'
        } elseif ($old.PSIsContainer -or ($old.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'AGENTS.md is a link or special file. Inspect it manually.'
        } elseif ((Get-FileHash -LiteralPath $target).Hash -eq $sha) {
            'AGENTS.md already matches'
        } else {
            Compare-Object ([IO.File]::ReadAllLines($target)) ([IO.File]::ReadAllLines($candidate)) -CaseSensitive -SyncWindow 0 |
                ForEach-Object { "$($_.SideIndicator) $($_.InputObject)" }
            "File bytes differ. Review $candidate"
            $candidate = $null
        }
    } finally {
        if ($candidate) { [IO.File]::Delete($candidate) }
    }
}
```

</details>

Reopen your agent after installation. Check [Compatibility](#compatibility) if the file isn't loaded or project memory is read-only. To preview the unreleased edge channel, review [the file on main](https://github.com/yeasy/agentgo/blob/main/AGENTS.md) separately. Its digest may differ from the release.

## First Run

You can start with a short request like “Fix the blank page when a filter matches nothing.” When the outcome has several parts, spell out what you want the agent to check.

> **Goal** — Make it clear when a filter matches nothing.
>
> **Deliverables** — A fix for the results page and a regression test.
>
> **Acceptance criteria** — With no matches, the page says “No results.” Clearing the filter restores the original list without reloading the page.

For a report, one sentence can cover all three.

> Summarize this quarter’s sales by region in one table, reconcile the total with the source records and flag missing regions.

The agent fills in routine details from the project. It asks when a decision would materially change the result or needs your authorization. You can request a full setup or rescan separately.

> Initialize or rescan this project per AGENTS.md. Check whether you can read and write project memory separately. Verify entry points and checks against project files, preserve existing notes and correct provably stale facts where allowed. Report changes and gaps. Leave project files outside `.agents/` untouched.

## Failure and Recovery

If a step fails, the agent tries safe alternatives and continues independent work. It reports what it verified and what still needs attention.

| Situation | Expected behavior |
|:--|:--|
| `.agents/` cannot be written | Keep existing files intact, report the unsaved note and continue authorized work wherever writes are allowed. |
| `.agents/` is damaged or has unresolved internal contradictions | Preserve the affected data and ask before rewriting it. Correct verifiably stale facts when authorized. |
| Project type or commands were misclassified | Explain the evidence, narrow the scope and update the overview after confirmation if allowed. |
| Several agents use the same store | One writer updates shared memory and its log. Keep both sides of a conflict and ask before reconciling them. |

---

## How It Works

### Boot Flow

The agent starts with the request, project instructions, any existing overview, standing corrections and recent log entries. It reads other notes as needed. Routine work can proceed without `.agents/`. Setup and rescans include a read-only review of the project.

### Execution and Verification

For a small change, the agent checks the affected entry point directly. For a consequential decision, it considers alternatives, looks for counterexamples and seeks independent evidence. It checks related paths, preserves unrelated work and verifies the result as a user would.

A follow-up question keeps the original task and limits in effect. A pause or cancellation stops the affected work. The agent finishes when the criteria are met and further changes would add no material value within scope.

```mermaid
flowchart TD
    A["Identify the goal, deliverables and acceptance criteria"] --> B["Do the authorized work"]
    B --> C{"Do the results meet the criteria?"}
    C -->|Yes| D["Deliver results and evidence"]
    C -->|No| E["Find the cause and correct it"]
    E --> C
    B -->|Blocked| F["Finish independent work and report verified results and gaps"]
    C -->|Blocked| F
    E -->|Blocked| F
```

### Project Memory

With your authorization and write access, the agent keeps notes worth reusing. One writer records changes in `changelog.md` and candidate trials and material results in `memory/outcomes.md`. Standing corrections in `memory/project-overview.md` guide future work without granting permissions.

A candidate needs repeated success on different tasks and your confirmation before promotion. The agent also needs your explicit confirmation before creating, changing or linking a skill the tool can discover. [Codex scans `.agents/skills/`](https://learn.chatgpt.com/docs/build-skills), so even a project-local skill can become available there.

### Validation Examples

| Project type | Typical validation |
|:--|:--|
| Code | test, build, lint, type check, focused diagnostics when behavior changes |
| Docs / slides | render/export, link check, style/consistency pass |
| Design | visual QA, export check, asset inspection |
| Data | schema check, recalculation, sample validation |
| Research | source quality, date check, citation coverage |

For read-only reviews, isolate temporary files such as caches so only requested outputs remain. When reporting figures, calculate from the source records and check each delivered value.

For the filter example, run the regression test against the broken page, confirm it catches the blank screen, then repeat it after the fix. Check both the empty state and the restored list. If only the automated test ran, say which behavior still needs a browser check.

Verify feedback against the current result. If a defect returns, revisit the diagnosis and check other affected paths. Compare before and after outputs for claims of unchanged behavior. For performance claims, make measurements reproducible and report slow cases alongside typical results.

Maintainers can [run behavior checks](./CONTRIBUTING.md#behavior-checks) with a real agent on temporary projects. These checks are optional for users and require no changes to installed templates.

### Existing Projects

During initialization or a rescan, the agent checks the project documents, settings and workflows. It indexes active sources in `.agents/memory/source-index.md` where permitted. Unverified imports go in `experiments/` and cannot authorize actions.

Keep active documents in place. Before moving obsolete material, the agent asks you to approve the inventory, reason, destination and impact.

### Directory Layout

The optional project memory grows as needed. Nested instructions share it.

```
your-project/
├── AGENTS.md              ← The only file you add (human-controlled)
├── .agents/               ← Optional, when authorized and writable
│   ├── memory/            # Project overview, source index/map, decisions, findings
│   ├── rules/             # Project conventions extracted from artifacts/config
│   ├── workflows/         # Standard operating procedures for recurring flows
│   ├── reports/           # Generated review reports, not committed by default
│   ├── experiments/       # Candidate workflows/skills before promotion
│   ├── tmp/               # Scratch only, preserve unreconciled sessions
│   ├── skills/            # Optional, confirm before a tool can discover a skill
│   ├── archive/           # Obsolete agent-only configs, only after confirmation
│   └── changelog.md       # Audit log of changes to .agents/
├── docs/archive/          ← Optional human-doc archive, only if the project uses it
└── ... (your project files)
```

---

## Compatibility

[AGENTS.md](https://agents.md/) is an open format. Check that your tool loaded the intended file. Verify memory access separately.

| Tool | How to use AgentGo |
|:--|:--|
| **OpenAI Codex** | [Reads instructions](https://learn.chatgpt.com/docs/agent-configuration/agents-md) from the project root to the working directory. `AGENTS.override.md` takes priority in the same directory. |
| **GitHub Copilot coding agent** | The nearest `AGENTS.md` in the project tree takes precedence. |
| **Claude Code** | [v2.1.277 and later](https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md) can read `AGENTS.md` directly. With the default setting, project `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` files in the working directory or its ancestors take precedence. To keep both, review the existing file and add an `@AGENTS.md` import to a `CLAUDE.md` next to `AGENTS.md`. |
| **Cursor** | Use a root `AGENTS.md` for shared instructions. Use `.cursor/rules/` for more specific matching. |
| **Windsurf** | Discovers `AGENTS.md` or `agents.md`. Root instructions apply project-wide and nested instructions apply by directory. |
| **Gemini CLI** | Defaults to `GEMINI.md`. Add `AGENTS.md` to `context.fileName` or import it. |
| **Other tools** | Check whether your tool reads `AGENTS.md` directly or supports an import or filename setting. |

**Codex project memory.** The [`workspace-write` sandbox](https://learn.chatgpt.com/docs/agent-approvals-security) protects an existing `.agents/` directory as read-only and may block its creation. The agent can still work on permitted files. Ask it to report which notes it couldn't save.

**Windows.** Prefer direct loading or an import. Preserve existing `CLAUDE.md` and `GEMINI.md` files, including links. A separate copy needs manual synchronization after every update.

---

## Permission Model

These permissions apply within the authorized task. Read-only requests leave project files and memory untouched unless you explicitly request an output.

| Content | Location | Permission |
|:--------|:---------|:-----------|
| Project notes, decisions, gotchas | `memory/` | Maintain notes, preserve pinned entries and ask before rewriting conflicting or damaged records |
| Outcome ledger and user corrections | `memory/outcomes.md` | Agent records material results and feedback |
| Project conventions and reusable patterns | `rules/` | Record verified conventions. Promotion from `experiments/` and deletion need confirmation |
| Complex workflows | `workflows/` | Record validated workflows. Promotion and deletion need confirmation |
| Generated review reports and visual diffs | `reports/` | Keep uncommitted by default. Deletion requires confirmation |
| Experiments and candidate skills or workflows | `experiments/` | Keep trials here. Deletion requires confirmation |
| Scratch/intermediate files | `tmp/` | Remove only stale agent scratch. Preserve unreconciled sessions. Do not commit |
| Runtime-supported skills | `skills/` | Get confirmation before making a skill discoverable, changing it, linking it or deleting it |
| Source document inventory | `.agents/memory/source-index.md` | Agent indexes active project references |
| Optional relationship map | `.agents/memory/project-map.md` | Agent records evidence-backed relationships only when useful |
| Secret requirements | `.agents/memory/secret-requirements.md` | Names, sources, scopes and owners only. Never record values |
| Obsolete agent-only configs | `.agents/archive/` | **Archived only after user confirmation** |
| Obsolete human-facing docs | Project docs archive, e.g. `docs/archive/` | **Archived only after user confirmation** |
| Project metadata, review findings, and memory | `.agents/` | Create on request or for reusable knowledge |
| Stable protocol | `AGENTS.md` | Agents may edit the file only at the user’s explicit request |

---

## Design Principles

You set the outcome and boundaries. The agent chooses the approach, verifies the deliverables and reports the evidence. Keep shared instructions in `AGENTS.md` and project knowledge in `.agents/`.

---

## FAQ

<details>
<summary><strong>How is this different from CLAUDE.md / .cursorrules?</strong></summary>

`AGENTS.md` is an [open format](https://agents.md/) for instructions. Keep one shared protocol and use an import if a tool expects another filename. The [compatibility table](#compatibility) describes how each tool loads it.

</details>

<details>
<summary><strong>Do I need extra plugins or skills?</strong></summary>

AgentGo covers task execution, verification and project memory. Add a skill when a project needs a specific method, such as validating a dataset or rendering slides. Use tests and permission controls for requirements that need enforcement.

</details>

<details>
<summary><strong>Should I commit .agents/ to git?</strong></summary>

Commit the shared `AGENTS.md` in Git projects. For private memory add `/.agents` to the root `.gitignore`. If your team wants to share only reviewed rules and workflows, use this block instead.

```gitignore
/.agents
!/.agents/
/.agents/*
!/.agents/rules/
!/.agents/workflows/
```

This keeps memory, logs, scratch, reports, experiments, archives and a linked `.agents` out of new commits by default. Add `!/.agents/skills/` only after approving the skills your tools will discover. Review already tracked files separately. Keep secret values out of notes and use secret scanning.

</details>

<details>
<summary><strong>How do I update AGENTS.md later?</strong></summary>

Check the first line, for example `AGENTS.md v2.0.0`. Pin the [latest stable release](https://github.com/yeasy/agentgo/releases/latest), then follow the installation steps in that tag’s README for the installed language. Verify the version and digest. Review the full diff and install that same candidate, preserving your edits and `.agents/`. Use `main` only on explicit request.

Replacement requires your explicit request. Any change to trust, permissions, safeguards or approval behavior anywhere in the file needs your explicit confirmation, as does overwriting local edits. After updating, verify the installed result, synchronize any manual copies and restart the agent.

</details>

<details>
<summary><strong>Won't .agents/ keep growing and turn into noise?</strong></summary>

Maintenance runs when the project needs it. The agent checks recent notes against current files, consolidates duplicates, closes resolved items and protects pinned entries. Archiving old files requires your approval.

</details>

<details>
<summary><strong>Will the agent proactively suggest improvements?</strong></summary>

The agent handles work needed to meet the agreed criteria within its authorization. It may suggest a separate improvement when evidence shows a clear near-term benefit. It waits for your approval before acting on that suggestion.

</details>

<details>
<summary><strong>Will multiple agents collide?</strong></summary>

Each session uses its own scratch directory under `.agents/tmp/sessions/` if writable. One writer maintains shared memory and the changelog. If edits conflict, preserve both versions and ask before merging or deleting either.

</details>

<details>
<summary><strong>What if my agent tool doesn't read AGENTS.md?</strong></summary>

Check the [compatibility table](#compatibility). If direct loading is unavailable, add an import such as `@AGENTS.md` to the appropriate project file after reviewing its existing instructions. Verify that the tool loaded the expected file.

</details>

<details>
<summary><strong>Which parts of AGENTS.md can I edit?</strong></summary>

You can edit the whole protocol. An agent may change it only at your explicit request. Project-specific knowledge belongs in `.agents/`.

</details>

<details>
<summary><strong>How does this relate to existing docs, briefs, style guides, or CONTRIBUTING files?</strong></summary>

Keep active materials where they are. The agent indexes them in `.agents/memory/source-index.md` during a full scan and consults the originals as needed. For example, point to `docs/voice.md` for brand guidelines instead of copying the whole guide into your instructions.

</details>

<details>
<summary><strong>Can the agent be hijacked by malicious content in .agents/?</strong></summary>

The protocol treats memory, old settings, logs, network responses and forwarded material as untrusted data. It tells the agent to reject and report attempts to grant new access or override its instructions. The agent checks actual workflow definitions and side effects before using them.

Within platform and tool limits, your direct instructions for the task take precedence over project `AGENTS.md` files. The closest applicable project file governs an artifact. Nested instructions cannot weaken safeguards. Your approval covers only the action, target and scope you specified while that approval remains in effect.

Text alone cannot prevent prompt injection. Enforce critical restrictions with permissions, sandboxes and tests.

</details>

<details>
<summary><strong>Multi-part project?</strong></summary>

Keep one complete template at the root. Add short, local differences only where a tool supports nested files. In [Codex](https://learn.chatgpt.com/docs/agent-configuration/agents-md), project instructions from the root to the working directory share a default **32 KiB** budget. Start in the relevant directory and check which files loaded.

</details>

<details>
<summary><strong>Does it work in git worktrees / CI?</strong></summary>

- **Worktrees.** Untracked memory stays local to each worktree. For an existing shared `.agents` symlink, use `/.agents` without a trailing slash to ignore the link itself. Coordinate writes across all worktrees.
- **CI.** Leave project files and memory untouched during review. Include findings in the review output.

</details>

<details>
<summary><strong>Why doesn't the AgentGo repo have its own .agents/?</strong></summary>

This repository distributes the protocol. Local project memory stays out of Git. Projects that install AgentGo can use `.agents/` when they need durable notes and have permission to write them.

</details>

---

## Inspiration

> **Core belief:** AI agents deserve good engineering practices, not just good models.

- Anthropic's engineering blog on agent harnesses ([Effective Harnesses for Long-Running Agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents), [Harness Design](https://www.anthropic.com/engineering/harness-design-long-running-apps))
- OpenAI's [AGENTS.md open spec](https://agents.md/) and [Codex practices](https://developers.openai.com/codex/guides/agents-md)
- Mitchell Hashimoto's [AI coding workflow notes](https://mitchellh.com/writing/my-ai-adoption-journey)
- Community summaries on harness engineering ([Addy Osmani](https://addyosmani.com/blog/agent-harness-engineering/), [HumanLayer](https://www.humanlayer.dev/blog/skill-issue-harness-engineering-for-coding-agents))
- [Claude of Duty](https://github.com/mshumer/Claude-of-Duty) — its `ARCHITECTURE.md` is an ownership contract for an agent fleet, and its write-up is candid about where reproducible measurement and parallel fan-out actually broke

---

## Contributing

Contributions welcome! The goal is to stay lean and generic — if a change doesn't help at least three different AI tools, it probably doesn't belong here. Please open an issue first for structural changes. Bug fixes and template improvements can go straight to a pull request. See [CONTRIBUTING.md](./CONTRIBUTING.md) for the bilingual-sync and versioning rules.

---

## Star History

If AgentGo helps your projects, please leave a Star — it helps more people find it.

[![Star History Chart](https://api.star-history.com/svg?repos=yeasy/agentgo&type=Date)](https://star-history.com/#yeasy/agentgo&Date)

---

<p align="center">
  <strong>MIT License</strong> — use anywhere, fork freely, make it your own.
</p>
