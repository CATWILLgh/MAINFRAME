---
name: mainframe-notifications
description: Application notifications via Bitrix24, Telegram, outbound webhooks, email or Web Push. Routing, templates, settings and retries. Excludes one-off sends and UI toasts.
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

Separate formatting, transport and administration. Persist important events
and expose enqueue failures. Call providers outside business transactions.
Bind personal subscriptions to authenticated users. Preserve event identity
and retry only eligible failed destinations or parts. Keep minimal evidence
without credentials. Propagate settings revisions across replicas without
wiping secrets or redirecting queued messages.

Exercise affected controls, persistence, worker failures and channels. Cover
all enabled channels for shared delivery changes or full integration.
Distinguish mocks, CI, provider acceptance and observed receipt. Report any
untested channel and remaining operator steps. Never substitute channels
silently. SMTP deployment belongs to infrastructure.
