# Connect one practice repository

The local workbench and the offline simulation work without this step. Use your own private practice project. The recommended path uses a GitHub App installed on one repository and manual preview. It does not need public hosting, an incoming webhook, a personal access token or an OAuth client secret.

## 1. Prepare

Open your own GitHub project in the browser. Copy its URL. Open a small pull request from another branch in that same project. It must be open and marked ready for review. For example, a URL ending in `/pull/7` means the PR number is **7**. A commit ID is a separate, longer identifier.

## 2. Register the app

1. Sign into [GitHub developer settings](https://github.com/settings/apps). Choose **New GitHub App**. Use a unique name such as your username followed by `-patchlens-lab`. Set Homepage URL to your repository URL.
2. Leave user authorization, callback and setup fields blank. Uncheck **Active** under Webhook for manual testing. Leave all optional features off.
3. Under Repository permissions, set **Contents** and **Pull requests** to **Read-only** for preview mode. Metadata read access is automatic. Leave all other optional permissions disabled. Enable **Read and write** for Pull requests only when publishing review comments is required.
4. Select **Only on this account** and create the app. Note the numeric **App ID**. Leave the client secret unused.
5. Navigate to **Credentials → Key pairs → New key**. GitHub will download a private key in `.pem` format. Store it in a separate `PatchLensKeys` folder outside the repository.Never commit, upload or share the private key.
6. In the app settings, **Install App** → choose your own account → **Only select repositories** → select only the practice repository → **Install**. Recheck the permissions.

## 3. Configure locally

If using the workshop kit, run `python3 lesson.py connect` from the kit folder. It asks for the repository name in owner/name form, App ID and the **path** to the key. Drag the file from Finder into Terminal for the path. A protected .env is created inside the project. If it exists, edit it locally instead of overwriting it. Restart your process after changing it.

From a standalone checkout, copy .env.example to .env and fill the three values. Use an absolute key path or one starting with ~/ and quote paths with spaces. Set file permissions with `chmod 600 .env`. In GitHub Desktop check that neither file appears under Changes. If either appears, stop and check .gitignore. If you accidentally expose a key, revoke it in app settings and create a fresh one.

## 4. Preview, inspect, optionally publish

From a standalone checkout run these commands with the correct number. The day guide gives equivalent workshop commands.

```sh
.venv/bin/python -m lens.bot preview 7
.venv/bin/python -m lens.bot preview 7 --ai
```

Preview requests read permissions for contents and PRs. The second command can send a short extract to the **local** Ollama service. For a separate bug search, use `.venv/bin/python -m lens.bot preview 7 --scan`. This sends changed functions and imports to the loopback Ollama endpoint. Check every suggestion yourself. A preview prints an exact head SHA. Confirm the repository, number, commit, findings and file paths. If ready to publish, replace SHA_FROM_PREVIEW with all 40 characters from the rules-only preview.

```sh
.venv/bin/python -m lens.bot post 7 --sha SHA_FROM_PREVIEW
```

This writes a real GitHub comment. Manual publication and the worker both use static checks only. Run it again on the same commit to see “unchanged”. After a fix, push the new commit, preview it and post using its new SHA. Expect one updated summary. Check the PR conversation. Never post to another person's repository without permission. Keep a redacted screenshot if you want demo evidence.

## Optional event processing

The receiver and worker are separate processes. Run the simulation first. For a controlled environment with a dedicated HTTPS endpoint, set WEBHOOK_SECRET to a long random value locally. Generate one with `python3 -c "import secrets; print(secrets.token_hex(32))"`. Use the same value under the app's Webhook settings. Enable the Pull request event, activate the webhook and direct it only to /webhooks/github on the receiver. Keep TLS verification enabled. Do not expose the local editor. Never forward private payloads to a public debugging channel.

```sh
.venv/bin/python -m uvicorn lens.hooks:from_env --factory --host 127.0.0.1 --port 8010
.venv/bin/python -m lens.bot status
.venv/bin/python -m lens.bot worker --publish
```

The receiver is loopback-only. GitHub cannot reach it without your own HTTPS ingress. Run a single worker from the same checkout and working directory as the receiver. The worker writes live PR summaries. AI text is preview-only, so the worker rejects `--ai` and `--scan`. Stop with Control+C. Look at status again. Disable webhooks and uninstall the practice app after testing if no longer needed.

## Troubleshooting

- **401** — Check the numeric App ID, clock, key and app pairing.
- **403** — Check approved repository permissions and API limits. Wait for the API's indicated reset when rate limited.
- **404** — Verify owner/name, installation selection, PR number and that the app was installed.
- **Stale** — Refresh the PR, make sure it is open and ready, then preview the latest commit.
- **No Python files checked** — Check for a .py change, missing patch, unsupported encoding or size. The bot reports skips.
- **Local AI unavailable** — Open Ollama on your Mac, check `ollama list`, or continue with rules only.

## Official references

[GitHub Apps](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app) · [Installation tokens](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app) · [Validating webhooks](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) · [PR files](https://docs.github.com/en/rest/pulls/pulls#list-pull-requests-files) · [Issue comments](https://docs.github.com/en/rest/issues/comments) · [Rate limits](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api)
