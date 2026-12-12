"""English UI texts (US / UK / Canada)."""

STRINGS = {
    # --- menu & common buttons
    "btn_add": "➕ Add",
    "btn_list": "📋 My subscriptions",
    "btn_check": "🔄 Check now",
    "btn_mail": "📧 Find in email",
    "btn_help": "❓ Help",
    "btn_cancel": "✖️ Cancel",
    "btn_use_known": "👍 Use this link",
    "btn_no_link": "No link",
    "btn_renew": "✅ Used it — renew",
    "btn_cancel_sub": "❌ No — cancel",
    "btn_cancelled": "Cancelled ✔️",
    "btn_changed_mind": "Changed my mind — renew",
    "btn_open_cancel": "🔗 Open the cancellation page",
    "btn_fu_yes": "✅ Cancelled — remove from list",
    "btn_fu_later": "⏳ Not yet",
    "btn_fu_keep": "↩️ No, I'll keep it",
    "btn_edit_name": "✏️ Name",
    "btn_edit_purpose": "📝 What it's for",
    "btn_clear": "Remove",
    "btn_yes_delete": "Yes, delete",
    "btn_yes_delete_all": "Yes, delete everything",
    "btn_no": "No",
    "btn_prop_add": "➕ Add",
    "btn_prop_no": "🙈 Not a subscription",
    "btn_scan": "🔍 Scan my inbox",
    "btn_found": "📩 Findings ({n})",
    "btn_revoked": "✔️ I removed the app password",
    "btn_docs": "📧 How the email check works",
    "btn_tz": "🕐 Time zone",
    "btn_export": "📤 Download my data",
    "btn_delete_all": "🗑 Delete all my data",
    "btn_agree": "✅ I agree",
    "btn_not_now": "Not now",

    "commands": [
        ("start", "Main menu"),
        ("add", "Add a subscription"),
        ("list", "My subscriptions"),
        ("mail", "Find subscriptions in email"),
        ("check", "Check upcoming charges"),
        ("privacy", "My data: export & delete"),
        ("terms", "Terms"),
        ("paysupport", "Payments & refunds"),
    ],
    "docs": [("email-check.md", "How the email check works")],
    "paysupport": ("💳 <b>Payments & refunds</b>\n\n"
                   "If you paid and access didn't unlock, or you'd like a refund, message: {contact}\n"
                   "Include the payment date and method (Tribute or Telegram Stars). We reply within 2 business days."),
    "terms": ("📄 <b>Terms</b>\n\n"
              "• The bot reminds you about renewals and helps you cancel what you don't need. It doesn't cancel "
              "subscriptions for you and has no access to your cards or accounts.\n"
              "• Finding subscriptions in emails works by keywords and can miss some — check what it finds.\n"
              "• Paid access is purchased via Tribute or Telegram Stars; price and term are shown before you pay.\n"
              "• Payment questions and refunds — /paysupport.\n"
              "• You can export or delete your data in “❓ Help”.{email_check}"),
    "terms_email_check": "\n• How the email check works: {url}",
    "no_contact": "via “❓ Help”",

    # --- periods & dates
    "period_labels": {"Weekly": "7d", "Monthly": "1m", "Quarterly": "3m", "Yearly": "12m"},
    "period_names": {"week": "week", "1m": "month", "3m": "3 months", "6m": "6 months", "12m": "year"},
    "period_days": "{n} days",
    "period_months": "{n} months",
    "when_today": "today",
    "when_tomorrow": "tomorrow",
    "when_in_days": "in {n} days ({date})",

    # --- time zones
    "tz_labels": {"Eastern": "Eastern (ET)", "Central": "Central (CT)", "Mountain": "Mountain (MT)",
                  "Arizona": "Arizona", "Pacific": "Pacific (PT)", "Alaska": "Alaska", "Hawaii": "Hawaii",
                  "Newfoundland": "Newfoundland", "Atlantic": "Atlantic (AT)", "Saskatchewan": "Saskatchewan",
                  "UK": "UK"},
    "tz_ask": ("🕐 To send reminders at {hour} your time, I need your time zone.\n\n"
               "📍 Tap “Send my location” (on your phone)\n"
               "or ✍️ just type what time it is for you now, e.g. 2:35 pm"),
    "tz_or_pick": "…or pick your time zone:",
    "tz_set": "🕐 Done: {tz}, it's {now} for you now. Reminders will arrive around {hour} your time.",
    "tz_skipped": "OK, keeping {tz}. You can change it in “❓ Help” → “🕐 Time zone”.",
    "tz_geo_failed": "Couldn't work out your time zone from the location. Type what time it is for you now, e.g. 2:35 pm",
    "tz_bad_time": "Didn't catch the time. Type it like 2:35 pm or 14:35",
    "btn_send_location": "📍 Send my location",
    "btn_skip": "Skip",

    # --- help
    "help": ("I keep track of your subscriptions and ask before every charge whether you still need it.\n\n"
             "{add} — a new subscription or free trial\n"
             "{list} — your list; 📅 change date, 🔗 cancel link, ✏️ name & what it's for, 🗑 delete\n"
             "{mail} — a one-time scan of your inbox for subscriptions\n"
             "{check} — upcoming charges right now\n\n"
             "📨 <b>You can also just forward me a receipt</b> — paste the email text into this chat "
             "or send the .eml file — and I'll pick out the subscription.\n\n"
             "I ask {days} days before each charge, every day at {hour}, until you answer."),
    "data_and_docs": "Your data and documents:",
    "support": "\n\nSupport: {contact}",

    # --- reminders
    "remind_ask": "🔔 <b>{name}</b> — renews {when}, {price}.{purpose}\n\nDid you use it this period?",
    "remind_topup": "💳 <b>{name}</b> charges {when} — {price}. Top up or unfreeze your subscriptions card.",

    # --- list
    "list_empty": "No subscriptions yet. Tap “{add}”, “{mail}”, or forward me a receipt email.",
    "list_line": "<b>{name}</b>{mark} — {price} / {period}, next: {when}",
    "list_total": "\nPer month:{total}",
    "check_none": "No charges in the next {days} days.",

    # --- subscription buttons
    "sub_not_found": "Subscription not found",
    "ans_renew": "Renewing",
    "renewed": "✅ Keeping <b>{name}</b>. Make sure the card has funds by {date} — I'll remind you the day before.",
    "cancelling": ("❌ Not renewing <b>{name}</b>.\n\n{how}"
                   "Don't top up the card — if you don't get around to cancelling, the charge will be declined."),
    "cancel_link": "Cancel here: {link}\n",
    "cancel_link_btn": "Tap the button below, cancel on the service's site and come back — I'll check how it went.\n",
    "followup_q": "Did you manage to cancel <b>{name}</b>? Remove it from your list?",
    "fu_later_ok": "OK, I'll ask about <b>{name}</b> tomorrow. If you don't get to it, just don't top up the card.",
    "saved_now": "💰 Cancelling <b>{name}</b> saves you {price} / {period} — that's {yearly} a year.",
    "saved_now_year": "💰 Cancelling <b>{name}</b> saves you {price} a year.",
    "saved_total": "\n\nAll in, I'm saving you per month:{total}",
    "auto_cancelled": ("⌛ The charge date for <b>{name}</b> has passed and you chose not to renew — "
                       "I'm treating it as cancelled and removing it from your list."),
    "monthly_report": "📊 In {month} I helped you save:{total}\n\nCancelled subscriptions: {names}.",
    "month_names": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                    "October", "November", "December"],
    "edit_what": "What do you want to change for {name}?",
    "ask_new_name": "New name for “{name}”?",
    "name_saved": "✏️ Saved: {name}",
    "ask_new_purpose_cur": "{name}: currently “{purpose}”. What do you use it for?",
    "purpose_saved": "📝 Saved: {purpose}",
    "purpose_cleared": "📝 Removed.",
    "cancel_no_link": "Cancel it in the service's account settings.\n",
    "ans_done": "Done",
    "cancelled": "🧹 <b>{name}</b> cancelled and removed from your list.",
    "delete_q": "Delete {name}?",
    "ans_deleted": "Deleted",
    "deleted": "🗑 {name} deleted.",

    # --- findings
    "src_mail": "in your inbox",
    "src_paste": "in this email",
    "proposal": ("📩 Found {source}: <b>{name}</b>\n"
                 "{price} / {period}, email dated {date}\n"
                 "<i>{subject}</i>{trial}"),
    "proposal_trial": "\n⚠️ Looks like a free trial — check when it ends.",
    "ans_already": "Already handled",
    "ans_wont_suggest": "Won't suggest it again",
    "prop_rejected": "🙈 {name} — not a subscription, won't suggest it again.",
    "ans_added": "Added",
    "prop_added": ("➕ <b>{name}</b> added: {price} / {period}, next charge ≈ {date}.\n"
                   "If the date is off, fix it with 📅 in “{list}”."),
    "found_none": "No pending findings.",
    "more_found": "…and {n} more. See all: “{mail}” → 📩 Findings.",
    "nothing_new": "No new subscriptions found in your inbox.",
    "already_have": "“{name}” is already on your list 👍",

    # --- pasted emails
    "paste_not_found": ("I couldn't find a subscription in that text 🤔\n"
                        "I need an amount with a currency and a sign of a recurring payment (subscription, monthly, "
                        "renews, plan…). Send the whole email — including the From and Subject lines — or the .eml file.\n"
                        "To add one manually, tap “{add}”."),
    "paste_ask_name": "I see a payment of {price} / {period}. What's the service called?",
    "file_too_big": "That file is too big (over 5 MB).",

    # --- add dialog
    "ask_name": "What's the service called?",
    "ask_purpose": ("What do you use {name} for? For example: “weekend movies”, “work mockups”.\n"
                    "I'll remind you of this when I ask whether to renew."),
    "ask_amount": "How much? For example: $9.99, £4.99 or 12.99 CAD",
    "bad_amount": "Didn't catch that. Example: $9.99",
    "ask_date": ("When is the next charge? For example: Dec 5, 12/05 or 2026-12-05.\n"
                 "For a free trial — the day it ends."),
    "bad_date": "Didn't catch the date. Example: Dec 5 or 2026-12-05",
    "ask_period": "How often is it charged? (or type e.g. 30d / 6m)",
    "bad_period": "Pick a button or type 30d / 6m",
    "url_current": "Current: {url}\n",
    "no_link_yet": "no link",
    "url_known": "I know the subscription page for this service:\n{url}\n\nUse it, or paste your own.",
    "url_ask": "Link to the page where you cancel it?\n",
    "url_hint": ("Just copy the address from your browser while the subscription/billing page is open — "
                 "I'll clean it up."),
    "url_edit_current": "{name}. Current cancellation link: {url}\nChange it?\n",
    "url_edit_none": "{name}. There's no cancellation link yet — send one.\n",
    "url_edit_known": "\n\nOr use the subscription page I know:\n{url}",
    "bad_url": "I don't see a link. Paste the page address or tap “{no_link}”.",
    "added": "Added: {name} — {price} / {period}, next charge {date}. I'll ask {days} days before.",
    "added_link": "\nCancel link: {url}",
    "cancelled_dialog": "OK, cancelled.",
    "url_saved": "🔗 Saved: {url}",
    "ask_new_date": "{name}: currently {date}. New date? (e.g. Dec 5 or 2026-12-05)",
    "date_saved": "📅 New date: {date}",

    # --- mail scan
    "mail_intro": ("📧 <b>One-time inbox scan</b>\n\n"
                   "I'll look through the last year of email once, find receipts and renewal notices, "
                   "and offer to add them.\n\n"
                   "• You'll need an <b>app password</b> — not your main email password.\n"
                   "• I don't store the password: it's used only during the scan.\n"
                   "• Read-only access. I don't keep the content of your emails.\n"
                   "• Afterwards you get a report, and I'll ask you to delete the app password.\n\n"
                   "Rather not give access? Just forward me receipt emails — that works too."),
    "mail_last": "\n\nLast scan: {date}, {email} — {total} emails checked, {proposed} suggested.",
    "scan_in_progress": "A scan is already running — wait for the report.",
    "consent": ("Before scanning, please confirm:\n\n"
                "• I'll connect to your inbox once, read-only, using an app password;\n"
                "• I'll read the subject lines of emails from the last {days} days, and open in full only "
                "those whose subject looks like a receipt or subscription notice;\n"
                "• I'll keep only what I find: service name, amount, billing period, email date and subject;\n"
                "• I won't store the password — it's used only during the scan.\n"),
    "consent_links": "\nDetails: {links}",
    "consent_declined": "OK, no scan. You can forward receipt emails to me anytime.",
    "consent_ok": "✅ Thanks, consent recorded.",
    "ask_email": "Your email address?",
    "bad_email": "That doesn't look like an email address. Example: name@gmail.com",
    "provider_unsupported": "😕 {why}\n\nYou can forward receipt emails to me instead.",
    "ask_host": ("I don't know this email provider. Send me its IMAP server address (e.g. imap.example.com) — "
                 "it's in your provider's help pages under “email apps” or “IMAP settings”.\n"
                 "Google Workspace (work email on Google) — send imap.gmail.com."),
    "bad_host": "That doesn't look like a server address. Example: imap.example.com",
    "ask_password": ("I need an app password:\n\n{howto}\n\n"
                     "🔒 I'll delete your message with the password from this chat right away. "
                     "The password is not stored — it's only used for the scan."),
    "checking_login": "Checking sign-in…",
    "login_rejected": ("❌ Your provider rejected the password. Make sure it's an app password and IMAP access "
                       "is on. Send the password again or tap “Cancel”."),
    "login_failed": "❌ Couldn't connect: {err}\nSend the password again or tap “Cancel”.",
    "login_ok": "✅ Signed in.",
    "scanning": "🔍 Looking through the last {days} days of email — usually a couple of minutes. "
                "I'll send what I find and a report.",
    "scan_auth_failed": "⚠️ Your provider rejected the password during the scan. Try again via “{mail}”.",
    "scan_failed": "⚠️ Couldn't scan your inbox: {err}",
    "report": ("📊 <b>Inbox scan report</b> {email}\n\n"
               "Period: {since} — {until}\n"
               "Emails in this period: {total} — I read only their subject lines\n"
               "Opened (subject looked like a receipt / subscription / renewal): {opened}\n"
               "Of those, with signs of a subscription: {found}\n"
               "New subscriptions suggested: {proposed}\n\n"
               "Email content was not saved. The inbox was opened read-only — nothing was deleted, sent "
               "or marked as read.\n"
               "🔐 The password was never written anywhere (not to the database, not to logs) and is no longer used."),
    "revoke": ("🔑 <b>Last step — delete the app password</b>\n\n{how}\n\n"
               "You don't need it anymore: the scan was one-time. Want to scan again later? Create a new one."),
    "ans_thanks": "Thanks!",
    "revoked_ok": "✔️ App password removed — the bot has no access to your email at all.",

    # --- data rights
    "export_caption": "📤 Everything I store about you. Your email content and password are never stored.",
    "delete_all_q": ("Delete <b>all</b> your data: subscriptions, findings, scan reports, consent records "
                     "and time zone?\nThis can't be undone."),
    "delete_all_done": ("🗑 Done. Deleted: {subs} subscriptions, {props} findings, {reports} reports.\n\n"
                        "Nothing about you is left in the bot's database. If you message the bot again, "
                        "we start from scratch.\nThis chat's history is kept by Telegram — you can clear it "
                        "from the chat menu."),

    # --- e-mail providers: how to create / revoke an app password
    "providers": {
        "gmail": {
            "howto": ("1. Turn on 2-Step Verification in your Google Account.\n"
                      "2. Open https://myaccount.google.com/apppasswords\n"
                      "3. Create an app password (any name, e.g. “Subscriptions”) and send it here."),
            "revoke": "Open https://myaccount.google.com/apppasswords and delete “Subscriptions” (trash icon).",
        },
        "yahoo": {
            "howto": ("1. Open https://login.yahoo.com/account/security\n"
                      "2. Tap “Generate app password” (or “Generate and manage app passwords”).\n"
                      "3. Name it “Subscriptions” and send the password here."),
            "revoke": "Open https://login.yahoo.com/account/security → manage app passwords → remove “Subscriptions”.",
        },
        "aol": {
            "howto": ("1. Open https://login.aol.com/account/security\n"
                      "2. Tap “Generate app password”.\n"
                      "3. Name it “Subscriptions” and send the password here."),
            "revoke": "Open https://login.aol.com/account/security → manage app passwords → remove “Subscriptions”.",
        },
        "icloud": {
            "howto": ("1. Open https://account.apple.com → Sign-In and Security → App-Specific Passwords.\n"
                      "2. Create a password and send it here."),
            "revoke": "Open https://account.apple.com → Sign-In and Security → App-Specific Passwords and revoke it.",
        },
        "yandex": {
            "howto": ("1. In Yandex Mail: Settings → Email clients → allow IMAP access with app passwords.\n"
                      "2. Open https://id.yandex.ru/security/app-passwords and create one for Mail.\n"
                      "3. Send it here."),
            "revoke": "Open https://id.yandex.ru/security/app-passwords and delete it.",
        },
        "mailru": {
            "howto": "Mail.ru: Settings → Security → Passwords for external apps — create one with IMAP access and send it here.",
            "revoke": "Mail.ru: Settings → Security → Passwords for external apps — delete it.",
        },
        "rambler": {
            "howto": "In Rambler Mail settings allow access for email apps and create an app password. Don't send your main password.",
            "revoke": "In Rambler Mail settings delete the app password or turn off access for email apps.",
        },
        "outlook": {
            "howto": ("Microsoft no longer lets email apps sign in to Outlook.com / Hotmail with a password, "
                      "so I can't scan these inboxes yet."),
        },
        "proton": {
            "howto": ("Proton Mail is end-to-end encrypted and only allows IMAP through Proton Mail Bridge "
                      "on your own computer, so I can't scan it."),
        },
        "_generic": {
            "howto": ("Create an app password in your email settings (sometimes called a password for "
                      "“third-party apps” or “IMAP”) and send it here. Don't use your main password."),
            "revoke": "In your email settings, delete the app password you created (usually under Security).",
        },
    },
}
