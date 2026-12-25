# Conversation memory

## Try a follow-up

Use the same named chat with the sample SQLite sales database and permission to call the sales tool.

1. **Show revenue by region.** Lumina queries all recorded dates.
2. **Now show only the highest performing region.** A fresh query ranks the regions by total revenue. Ties use the region name as a secondary sort key.
3. **Compare it with last year.** Lumina keeps the selected region and compares this calendar year through today with the equivalent dates one year earlier. February 29 maps to February 28 when necessary. The answer includes both cutoff dates. Missing records cannot establish zero revenue.
4. **What could be the reason behind this change?** Two totals cannot establish causality. Lumina suggests evidence to examine.
5. **What did we discuss?** The answer lists up to five recent analysis topics.

These follow-ups use explicit rules. Filtered rankings and ambiguous comparisons ask for clarification. Source data can be incomplete even when both years have rows. Dates use the API host's calendar.

## What persists

| Layer | Scope | Lifetime |
| --- | --- | --- |
| Follow-up context | Account and named session | 30 minutes from the last relevant analysis |
| Latest report snapshot | Account and session, including default | 30 days after the most recent completed turn |
| Explicitly saved answers | Account, up to 50 items | 30 days from saving, oldest evicted first |
| Browser chat history | Account on this browser, up to 20 stored chats | Old chats filtered on load after 30 days |

A short follow-up can use the last relevant resolved question up to 500 characters, route, selected region, pending grouping and at most two file references. Current file IDs are checked again. General replies and calculator turns preserve the prior context without refreshing its time. Approved sensitive requests do not seed new follow-up context. The unnamed and default sessions do not carry context forward.

The latest full analysis snapshot is stored separately from the compact context inside the same SQLite session record for report generation. Saved answers can contain sensitive text. They are never automatically inserted into prompts. Store the database and browser profile on protected storage. Existing in-process saved answers from earlier versions are not migrated. Expired records are cleaned on access. The new expiry policy only manages session snapshots tracked by this version.

## Saved answers and deletion

Use **Save** on a response, then **Saved answers** to search, reuse the question or delete its saved copy. Review a reused question before submitting it. It runs with current data and permissions. The original answer remains a historical snapshot until deleted or expired.

**Hide** removes a card from the current view. The sidebar delete action clears the local chat and its server-side session and saved answers. It invalidates pending approvals and prevents older in-flight analysis writes from restoring the conversation. Files, exported reports, other browser copies, backups and external logging are separate.

| Authenticated request | Behavior |
| --- | --- |
| POST /api/memory/save | Save question, answer, session_id and optional metadata |
| GET /api/memory/recall?query=budget | Search the signed-in account's saved questions and answers |
| DELETE /api/memory/saved/{id} | Delete one owned saved answer |
| DELETE /api/memory/session?session_id=one | Clear one session and its saved answers |

POST analysis and the final streaming event expose context_used, resolved_question and context_summary. A stale or deleted conversation can return HTTP 409 during a concurrent update. Refresh the conversation before retrying.

## Local verification

Run the following command in an isolated checkout. The fixture resets the sample sales database.

```bash
python -m pytest tests/integration/test_memory_turns.py tests/integration/test_conversation.py -q
```
