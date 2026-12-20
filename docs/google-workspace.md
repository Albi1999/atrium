# Connecting Google Workspace

Atrium reads Gmail, Calendar, Drive, Docs and Tasks through
[workspace-mcp](https://github.com/taylorwilsdon/google_workspace_mcp), an open-source (MIT)
MCP server. Your Google credentials stay on your machine. You create your own OAuth client, so
no third party is involved.

## 1. Create an OAuth client (one-time, about 10 minutes)

1. Open the [Google Cloud Console](https://console.cloud.google.com/) and create a project,
   for example `atrium-local`.
2. Under **APIs & Services → Library**, enable the APIs you want: **Gmail API**, **Google
   Calendar API**, **Google Drive API**, **Google Docs API** and **Google Tasks API**.
3. Under **APIs & Services → OAuth consent screen**, choose **External**, fill in the app
   name and your email, and add yourself as a **test user**.
4. Under **APIs & Services → Credentials**, choose **Create credentials → OAuth client ID →
   Desktop app**. Copy the client ID and client secret.

## 2. Configure Atrium

Install [uv](https://docs.astral.sh/uv/) (it provides `uvx`, which downloads and runs
workspace-mcp):

```bash
brew install uv            # or: curl -LsSf https://astral.sh/uv/install.sh | sh
```

In `.env`:

```dotenv
WORKSPACE_MCP_MODE=stdio
USER_GOOGLE_EMAIL=you@gmail.com
GOOGLE_OAUTH_CLIENT_ID=1234567890-abc.apps.googleusercontent.com
GOOGLE_OAUTH_CLIENT_SECRET=GOCSPX-...
```

Restart Atrium. The **Settings** page should show *MCP server (stdio)* with the number of
available tools.

## 3. Authorise once

Open **Settings** and click **Connect Google account**. A Google sign-in tab opens (a link is
also shown in case it does not). Choose your account and approve the scopes. Google will warn
that the app is unverified: that is expected for a personal OAuth client, so choose
**Advanced → Go to Atrium**. The browser is then sent back to `localhost:8000`, where
workspace-mcp stores the tokens locally and refreshes them automatically.

Why from Settings and not from the chat? In stdio mode workspace-mcp receives Google's
redirect on a small listener inside the process that started the sign-in. Agent tool calls
run in short-lived MCP processes, so a link produced during a chat turn stops working when the
turn ends. The Settings button starts the flow from Atrium's long-lived MCP connection instead.

## Options

- **Read-only mode.** Append `"--read-only"` to `WORKSPACE_MCP_ARGS` to remove every tool
  that sends, creates or deletes.
- **Fewer services.** Edit the `--tools` list in `WORKSPACE_MCP_ARGS`, e.g.
  `["workspace-mcp", "--tool-tier", "core", "--tools", "gmail", "calendar"]`.
- **HTTP mode.** Run the server yourself (useful with Docker or when several clients share
  it):

  ```bash
  GOOGLE_OAUTH_CLIENT_ID=... GOOGLE_OAUTH_CLIENT_SECRET=... \
    uvx workspace-mcp --transport streamable-http --tool-tier core
  ```

  Then set `WORKSPACE_MCP_MODE=http` and `WORKSPACE_MCP_URL=http://localhost:8000/mcp`.

## Daily report by email

Set `REPORT_EMAIL_ENABLED=true`. The briefing is sent from and to `USER_GOOGLE_EMAIL` with the
`send_gmail_message` tool. The report agents themselves never get write tools. Sending is a
deterministic step after the report is written.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Settings shows an error mentioning `uvx` | Install uv and restart Atrium |
| A Google API "has not been used in project" | Enable that API in the Cloud Console |
| `access_denied` / "has not completed the Google verification process" | Add your account under **Audience → Test users** |
| "localhost refused to connect" after approving | The sign-in was started from an old link: use **Settings → Connect Google account** |
| Port 8000 already in use | Another workspace-mcp instance is running: stop it or use HTTP mode |
