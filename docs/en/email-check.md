# How the email check works

The bot can look through your inbox once and find your subscriptions: receipts, renewal notices and trial
emails. The check is optional. The bot works fully without it: add subscriptions by hand or forward
individual receipt emails to the chat.

## In short

- You need an **app password**, not your main email password.
- The password is **never stored**: not in the database, not in logs. The bot deletes your message with
  the password right away.
- Your mailbox is opened **read-only**: nothing is deleted, sent or marked as read.
- Email contents are **not stored**.
- After the check you get a report, and the bot asks you to delete the app password.

## How the check runs

1. Tap “📧 Find in email” → “🔍 Scan my inbox” and confirm with “✅ I agree”.
2. Enter your email address. The bot detects your provider and shows where to create an app password.
3. Send the app password. The bot deletes that message and checks that it can sign in.
4. The bot connects to your Inbox over an encrypted connection (IMAP over SSL):
   - for emails from the last 365 days it reads **only the subject line**;
   - emails whose subject contains words like “receipt”, “invoice”, “subscription”, “renewal”, “trial”
     are opened in full: at most 300 emails and 300 KB per email;
   - promotional emails (“sale”, “% off”) and one-time purchases are skipped.
5. The bot sends what it found with “➕ Add” and “🙈 Not a subscription” buttons, then a report.
6. The bot shows where to delete the app password at your provider. After that it has no access to your email.

## What is stored

| What | Why |
| --- | --- |
| Service name, amount, currency, billing period, date and subject of the email found (up to 120 characters) | to offer adding the subscription |
| Your email address, date of the check, how many emails were scanned, opened and matched | the scan report |
| Date and version of your consent | a record that you allowed the check |

All of it is deleted with “🗑 Delete all my data” in “❓ Help”.

## What is not stored

- your app password;
- email bodies, attachments, sender and recipient addresses;
- emails and `.eml` files you forward to the chat: only the fields from the table above are kept.

## Good to know

- An app password technically gives full IMAP access to your mailbox. “Read-only” is a limit in the bot's
  code, not in the password. That's why you should delete it after the check.
- The message with your password passes through Telegram's servers before the bot deletes it.
- Matching works by keywords and can miss some subscriptions or get an amount wrong. Check what it finds.

## Supported providers

Gmail, Yahoo Mail, AOL Mail, iCloud Mail, Yandex, Mail.ru, Rambler, and any IMAP mailbox if you enter the
server address yourself.

Not supported: Outlook and Hotmail (Microsoft no longer lets mail apps sign in with an app password) and
Proton Mail (IMAP only through Proton Bridge on your own computer).

## Source code

All the email code is in [`mailscan.py`](../../mailscan.py). You can read it and confirm it does only what
is described above.
