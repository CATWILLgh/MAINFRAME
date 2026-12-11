---
name: mainframe-notifications
description: Application notification routing, settings, templates, and delivery via Bitrix24, Telegram, webhooks, email, or Web Push. Excludes one-off sends and UI toasts.
---

# Application notifications

Connect committed events to authorized recipients and administrative controls
using the project's stack, design and job system. Select only required channels.
Do not add brokers, frameworks or bot agents by default.

Trace existing events, transactions, jobs, recipients, tenants, settings,
authorization, CSRF, secrets, UI and tests. Verify provider capabilities.
Resolve only outstanding policy affecting access, disclosure, loss, duplication
or delay. Verify separate authority for real sends, external registration or
production credential rotation.

## Load by current decision

- [Delivery](references/delivery.md): event contract, durability, retries,
  isolation, pause behavior, ordering and honest outcome states.
- [Settings and interface](references/interface.md): page outcome, master/channel
  switches, events, templates, recipients, secret updates and distinct actions.
- [Bitrix24](references/bitrix24.md): portal webhook versus bot-token auth,
  registration, messages, optional event consumption and recovery.
- [Telegram](references/telegram.md): Bot API delivery and channel constraints.
- [Webhook](references/webhook.md): an independent outbound integration channel,
  signed delivery, recipient contract and endpoint security.
- [Email](references/email.md): submission security, partial acceptance and retries.
- [Web Push](references/web-push.md): browser subscriptions, ownership and receipts.
- [Verification](references/verification.md): failure scenarios, rendered UI and
  authorized channel acceptance. Each channel reference links its primary sources.

Use the appropriate engineering method for code and `mainframe-testing` for test
boundaries. Use `mainframe-secrets` for actual credential delivery. Infrastructure
changes belong to `mainframe-infrastructure`, within the existing task authority.

## Verify delivery

Separate formatting, transport and administrative actions. Persist important
events, expose enqueue failures and keep provider calls outside business
transactions. Keep personal subscriptions tied to authenticated users.

Preserve event identity across retries. Retain bounded evidence without excess
content or credentials. Prevent replay to successful destinations. Propagate
settings revisions across replicas without wiping secrets or redirecting
queued messages.

Exercise controls, persistence, worker failures and each enabled channel.
Distinguish mocks, CI, provider acceptance and observed receipt. Report any
untested channel and remaining operator steps. Never substitute channels
silently. SMTP deployment belongs to infrastructure.
