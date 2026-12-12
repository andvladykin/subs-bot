# Security

## Reporting a vulnerability

Please don't open a public issue. Email [email] or message [@contact] on Telegram with a description and steps to
reproduce. We'll respond within [3] business days.

## Security model

**What we protect:** access to the user's mailbox and their list of subscriptions.

| Risk | Mitigation |
|---|---|
| Email password leaking from the database | the password is **never stored**: it is passed as a function argument for one scan and never written to the DB, files or logs |
| Password left in chat history | the bot deletes the message with the password immediately |
| Password still valid after the scan | the bot asks the user to revoke the app password and gives provider-specific steps |
| User gives their main password | the bot asks only for an app password and explains how to create one |
| Bot modifies the mailbox | the folder is opened `readonly`, messages are fetched with `BODY.PEEK`; the code has no delete, move, flag or send commands |
| Interception | IMAP over SSL only (`IMAP4_SSL`, port 993) |
| Access to another user's data | every DB query is filtered by the `user_id` of whoever pressed the button |
| Abuse of a private deployment | `ALLOWED_USERS` restricts who can use the bot |
| Over-collection | from emails only name, amount, currency, period, date and subject (≤120 chars) are kept |
| Data subject requests | in-bot export (JSON) and one-tap deletion across all tables |

## Known limitations

- The message with the password passes through Telegram's servers before the bot deletes it.
- Python can't reliably wipe a string from RAM; the password disappears when the garbage collector frees it.
  Whoever can read the process memory already controls the server, so the server itself must be secured.
- An app password grants full IMAP access. “Read-only” is a property of the bot's code, not of the password.
  That's why revoking it after the scan matters.

## Recommendations for operators

- Run the bot as a dedicated non-sudo user; `chmod 600 subs.db .env`.
- Don't enable DEBUG logging in production.
- Encrypt backups of `subs.db`.
- Keep dependencies updated (`pip install -U -r requirements.txt`).
