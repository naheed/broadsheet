# Agent Guidelines for Broadsheet

All AI agents (Antigravity, Claude Code, Codex, Gemini, Cursor) working in this repository MUST follow these workflow and safety rules.

## 1. Issue / Epic First (Required Before Starting Work)

- **Never start implementing features, refactors, doc cutovers, or infrastructure changes without a tracking GitHub issue or epic.**
- Before editing code or deploying, check existing open issues (`gh issue list --state open --limit 50`) to avoid duplicating work.
- If no matching tracker exists, open a GitHub issue or epic first with the scope, phased plan, and exit criteria so other collaborating agents can see the roadmap and avoid stepping on each other.
- **Post interim milestone updates** as comments on the tracking issue/epic whenever a phase completes, a service is deployed, a PR is opened, or review findings are resolved.
- **Link every pull request** to its tracking issue or epic (`Part of #<epic>` or `Closes #<issue>`).

## 2. PR Reviews & Merge Readiness

- Before merging (or declaring a PR ready to merge), check all automated and human PR review comments (including Codex review findings).
- Address every legitimate finding with code fixes and regression tests, reply or summarize resolutions on the PR, and confirm GitHub Actions CI (`verify`) is green.

## 3. Repository & Privacy Invariants

- **Zero personal data or project secrets in git:** Never commit GCP project IDs, Firebase API keys, `.firebaserc`, `firebase-applet-config.json`, personal email addresses, or private Gmail label names.
- **Gmail is strictly read-only:** Broadsheet never requests Gmail OAuth scopes and never modifies Gmail labels, read state, or messages.
- **Anthropic directory bundle (`claude-directory-plugin/`):** Do not make unrelated edits inside `claude-directory-plugin/`—every commit there triggers an automated directory review scan.
- **Standard library only for scripts:** Keep Python scripts under `skills/broadsheet/scripts/` dependency-free (Python standard library only, no third-party packages, and zero `sqlite3` imports on `/mcp/v2` Cloud Run code paths).
