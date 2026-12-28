# Set up Broadsheet in Google Antigravity

You need Python 3.10 or later.

## Install Broadsheet

```bash
agy plugin install https://github.com/naheed/broadsheet
```

In the desktop app, Broadsheet appears under **Plugins > Installed**.

## Connect Gmail

In the desktop app, open **Plugins > Marketplace**, and add **Gmail**. Then open it under **Installed**, and connect your account with read-only access.

Gmail sign-in from the command line has open problem reports on [Linux](https://github.com/google-antigravity/antigravity-cli/issues/1820) and [Windows](https://github.com/google-antigravity/antigravity-cli/issues/1569).

## Make your first issue

> Set up Broadsheet with my Gmail.

Without Gmail, use feeds:

> Build a Broadsheet issue from these RSS feeds: ...

The issue opens in a pane beside the chat. On Google AI Pro or Ultra, pick **Orchestrator** as the model.

Next time, ask "Catch me up in Broadsheet."

## Get an issue every morning

1. In the desktop app, send:

   ```text
   /automation every morning at 7am, use Broadsheet to catch me up on my Gmail newsletters from my saved profile, keep Gmail read-only, check Story Arc continuity, pre-run Go Deeper on the top 2 stories, and save my morning issue as an artifact
   ```

2. Approve the test run, so that Antigravity saves the permissions.
3. Turn on the schedule in the **Automations** tab.

## Use the command line

- If a feed fails with `Could not resolve hostname`, allow Antigravity to run the command outside its sandbox.
- To read the issue, reply "Open the issue in my browser."
