# Agent guidelines for Broadsheet

Every AI agent that works in this repository must follow these rules.

## Start with an issue

- Before you edit code or deploy, look for an open GitHub issue that covers the work. If there is none, open one with the scope, plan, and exit criteria.
- Comment on the issue when a phase completes, a service is deployed, a pull request opens, or review findings are resolved.
- Link every pull request to its issue with `Part of #<epic>` or `Closes #<issue>`.

## Before you merge

- Read every automated and human review comment on the pull request.
- Fix each legitimate finding, add a regression test, and reply with what you did.
- Check that the `verify` check in GitHub Actions is green.

## Privacy and code rules

- **No personal data or secrets in git.** Never commit GCP project IDs, Firebase API keys, `.firebaserc`, `firebase-applet-config.json`, personal email addresses, or private Gmail label names.
- **Gmail is read-only.** Broadsheet never requests Gmail OAuth scopes, and never changes Gmail labels, read state, or messages.
- **Change `claude-directory-plugin/` only for a release.** Every commit there starts a directory review.
- **Use only the Python standard library** in `skills/broadsheet/scripts/`. Never import `sqlite3` in code that `/mcp/v2` runs.
- **Follow the [writing principles](docs/WRITING_PRINCIPLES.md)** when you change docs.
