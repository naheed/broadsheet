# Submit to Gemini

You submit the hosted server through Google Connected Console. [Apply for access](https://developers.google.com/connected-apps) first.

You need a test account that signs in without two-factor authentication. To fill it with sample data, run [`tools/seed_reviewer.py`](../../tools/seed_reviewer.py).

## Test in Gemini

1. Open `https://gemini.google.com/devmode`, select **+ Create new**, and enter `https://broadsheet-mcp.cloud.run/mcp/v2`.
2. Sign in with Google.
3. Under **Tool Schemas**, check that all 17 tools appear.
4. Run each example prompt below. Check that the issue appears in the chat, and that **Event Log** shows no errors.

## Listing

| Field | Enter |
| --- | --- |
| Category (permanent) | Productivity |
| Connection type (permanent) | MCP server |
| Server URL | `https://broadsheet-mcp.cloud.run/mcp/v2` |
| Requires authorization | Yes, user-delegated |
| Icon | [`assets/icon-512.png`](../../assets/icon-512.png) |
| Privacy policy | `https://github.com/naheed/broadsheet/blob/main/PRIVACY.md` |
| Terms | `https://github.com/naheed/broadsheet/blob/main/TERMS.md` |

**Description**

```text
Turns the newsletters, blogs, and feeds you follow into one short issue, inside your AI assistant.
```

**Capabilities**, one per entry

```text
Catch up on newsletters and public RSS or Atom feeds since your last visit without duplicates
Track developing Story Arcs across days and recall saved stories from your reading desk
Turn a pasted news digest or reading notes into a calm magazine issue with original sources
Switch any issue between Brief, Editorial, and In-Depth reading modes
```

**Example prompts**, one per entry

```text
@Broadsheet catch me up on my newsletters since my last visit in editorial mode
@Broadsheet build an in-depth issue from https://blog.python.org/feeds/posts/default
What Story Arcs am I following in Broadsheet, and what changed since last week?
```

## Submit

1. Create the app, and enter the listing.
2. [Verify the domain](../DEPLOYMENT.md#google-connected-apps).
3. Add the test account, then select **Sync tools** and fix any errors.
4. Select **Send for review**.
5. When the status is **Ready to publish**, select **Publish**.
