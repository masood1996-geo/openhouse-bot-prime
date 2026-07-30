# Antigravity Security Fix Plan

This document turns the recent review findings into an implementation plan for the Antigravity codebase.

## Goal

Fix the current security and authorization gaps without changing the intended product behavior more than necessary.

## Priority Order

1. Protect the public crawl trigger.
2. Add real authorization boundaries to the Telegram bot.
3. Harden Telegram web login against replay.
4. Remove secret leakage from logs and debug output.

## 1. Secure `/hunt`

### Problem

`/hunt` in `openhouse/web/views.py` can currently be triggered by anyone over HTTP.

### Required changes

- Change `/hunt` to `POST` only.
- Require authentication for the route.
- Accept one of these patterns:
  - A shared secret header such as `X-OpenHouse-Trigger-Secret`
  - A scheduler-only token from env/config
  - Internal-only deployment gating if running behind trusted infrastructure
- Reject unauthorized requests with `401` or `403`.
- Add basic rate limiting or idempotency protection if practical.

### Suggested implementation

- Add a helper in `openhouse/web/views.py` that validates a trigger secret from:
  - `OPENHOUSE_HUNT_TRIGGER_SECRET`
  - or a config key such as `website.hunt_trigger_secret`
- Use `hmac.compare_digest()` for secret comparison.
- Return JSON error responses for rejected requests.

### Acceptance criteria

- Anonymous `GET /hunt` no longer works.
- Anonymous `POST /hunt` no longer works.
- Authenticated `POST /hunt` still triggers a crawl.
- Existing tests are updated or new tests are added for authorized and unauthorized access.

## 2. Add Telegram Authorization Boundaries

### Problem

The Telegram bot in `ai_telegram_bot.py` auto-registers any chat and stores one global `user_prefs.json` for everyone. Any user can subscribe and change shared preferences.

### Required changes

- Stop auto-registering every chat that sends `/start` or a normal message.
- Add an allowlist or admin approval model.
- Store preferences per chat ID, not globally.
- Keep notification enrollment per chat ID.
- Restrict preference-changing commands and AI-generated preference updates to the current authorized user only.

### Suggested implementation

- Replace the single `UserPrefs` storage model with per-user storage keyed by Telegram chat ID.
- Suggested file structure:
  - `user_prefs/<chat_id>.json`
  - or a single JSON file keyed by chat ID
- Add a small authorization layer:
  - `ALLOWED_CHAT_IDS` from env
  - or an admin-managed allowlist file
- On `/start`:
  - If chat is allowed, register it
  - If not allowed, reply with a denied message and do not register it
- In `handle_message()`:
  - Load prefs for `update.effective_chat.id`
  - Apply AI `update_prefs` changes only to that chat's prefs
- In `crawl_job()`:
  - Send notifications only to authorized and subscribed chats

### Acceptance criteria

- Unauthorized chats do not get registered.
- One user's `/pause` does not pause notifications for everyone.
- One user's AI chat preference changes do not affect other users.
- Notifications are still delivered to authorized subscribers.

## 3. Prevent Replay in Telegram Web Login

### Problem

`openhouse/web/views.py` validates Telegram login HMAC but does not verify `auth_date` freshness. It also uses plain equality for hash comparison.

### Required changes

- Parse and validate `auth_date`.
- Reject stale login payloads.
- Use `hmac.compare_digest()` for hash comparison.
- Keep behavior compatible with Telegram login flow.

### Suggested implementation

- Add a configurable max age such as 300 seconds.
- Validate:
  - `hash` exists
  - `auth_date` exists and is an integer
  - current time minus `auth_date` is within allowed window
- Compare the received hash and calculated hash with `hmac.compare_digest()`.
- Avoid logging sensitive request details on failed auth.

### Acceptance criteria

- Fresh valid Telegram login still works.
- Old signed login links are rejected.
- Invalid hashes are rejected.
- Tests cover valid, stale, and invalid login attempts.

## 4. Remove Secret Leakage from Logs

### Problem

Verbose logging currently exposes webhook URLs and can expose the Telegram bot token.

### Required changes

- Redact secrets in config debug output.
- Remove direct logging of:
  - Telegram bot token
  - Slack webhook URL
  - Mattermost webhook URL
  - any API key or secret-like value
- Keep logs useful without exposing credentials.

### Suggested implementation

- In `openhouse/config.py`:
  - redact webhook URLs in `__repr__()`
- In notifier senders:
  - remove token/webhook debug lines
  - if needed, log only that a notifier is configured
- In `openhouse/logging.py`:
  - keep verbose mode, but ensure config rendering is sanitized before logging

### Acceptance criteria

- No full bot token appears in logs.
- No full Slack or Mattermost webhook appears in logs.
- Verbose logs still provide operational debugging value.

## Recommended Extra Hardening

These were not the highest-priority findings, but they are worth doing after the four items above.

### Runtime secret handling

- Avoid writing plaintext runtime secrets to `bot_runtime_config.yaml` when possible.
- Prefer in-memory config or environment-based injection.
- If a temp file is unavoidable, write it to a temp directory and delete it after startup.

### Dummy login safety

- Ensure the dummy login path is only available in explicit local development mode.
- Never expose dummy login in a public deployment.

### Tests

Add or update tests for:

- unauthorized `/hunt`
- authorized `/hunt`
- stale Telegram login
- invalid Telegram login hash
- per-user Telegram preferences
- unauthorized chat rejection
- secret redaction in config/log output

## Suggested File Targets

- `openhouse/web/views.py`
- `openhouse/web/templates/index.html`
- `ai_telegram_bot.py`
- `openhouse/user_prefs.py`
- `openhouse/config.py`
- `openhouse/logging.py`
- `openhouse/notifiers/sender_telegram.py`
- `openhouse/notifiers/sender_slack.py`
- `openhouse/notifiers/sender_mattermost.py`
- relevant test files under `test/`

## Definition of Done

- All four findings are fixed in code.
- Tests exist for the new auth and isolation behavior.
- Secrets no longer appear in debug logs.
- Public deployment no longer allows anonymous crawl triggering.
- Telegram users are isolated from one another by authorization and per-user state.
