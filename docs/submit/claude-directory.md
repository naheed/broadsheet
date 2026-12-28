# Submit to Claude

Claude has two listings: a connector (the hosted server) and a plugin (the skill). Manage both at [claude.ai/directory/manage](https://claude.ai/directory/manage).

## Connector

| Field | Enter |
| --- | --- |
| Server URL | `https://broadsheet-mcp.cloud.run/mcp/v2` |
| Sign-in | Required, with OAuth |
| Reads or writes data | Both. It writes only to the reader's own Broadsheet account. |
| Whose API it uses | Our own |
| Personal health data | No |
| Sponsored content | No |

To edit the listing, open it, save your changes, and submit them for review. If the portal doesn't let you change the server URL, email `mcp-review@anthropic.com`.

## Plugin

| Field | Enter |
| --- | --- |
| Repository | `naheed/broadsheet` |
| Plugin path | `claude-directory-plugin` |

### Data answers

These describe the `/mcp/v2` server.

**Does it read or store personal data?** Yes.

> Readers sign in with Google. Broadsheet keeps the content they share with it to serve them: preferences, last visit, stories covered and read, story history, saved stories, Story Arcs, and what Claude sends for each issue, including passages quoted from emails. Claude's own Gmail connector reads email, only when the reader asks. Broadsheet has no access to Gmail.

**Does it send data to other services?** Yes.

> Claude sends story drafts and feed addresses to the Broadsheet server, which runs on Google Cloud. The server sends the stories, the text of the public articles behind them, the reader's chosen focus, and their active Story Arcs to the Google Gemini API to edit the issue and find background. It never sends raw emails. The server opens public feeds and articles, and Claude may open publisher links to check facts.

**How long does it keep data?**

> Covered links, read marks, and email hashes: 180 days. What Claude sends for each issue: 90 days. Past stories: 90 days in full, then one short line until the reader deletes it. Preferences, saved stories, and Story Arcs: until the reader deletes them. Server logs: 30 days. Public articles stay in a shared library with no record of who read them. Readers can export or delete their data at any time.

**Is it for people under 18?** No.

### Publish a new version

Every commit to `claude-directory-plugin/` starts a new scan, so change that folder only for a release. Don't add web addresses or file names such as `README.md` to its text, because the scan can refuse them.

1. Raise `version` in `claude-directory-plugin/.claude-plugin/plugin.json` to match the root `plugin.json`.
2. Validate the folder:

   ```bash
   claude plugin validate ./claude-directory-plugin --strict
   ```

3. Merge the change, then follow its [status](https://claude.com/docs/directory/submission-status) in the portal. The published version stays live during the review.
