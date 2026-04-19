"""
Gmail Cleanup Script
Deletes promotional/junk emails while preserving important ones.

Setup:
  pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
  Place credentials.json (from Google Cloud Console) in the same directory.

Usage:
  python gmail_cleanup.py                         # dry run, all default categories
  python gmail_cleanup.py --delete                # trash all default categories
  python gmail_cleanup.py --delete --include-inbox  # also clean primary inbox
  python gmail_cleanup.py --delete --categories social promotions  # specific categories only
  python gmail_cleanup.py --list-categories       # show all available categories
"""

import argparse
import time
import os
import pickle
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

# ── Category definitions ───────────────────────────────────────────────────────
# Each entry: (key, label, query, include_by_default, safety_exclusions)
# safety_exclusions overrides the default SAFE_QUERY_EXCLUSIONS for that category.
#
# Travel is excluded by default — it contains real itineraries worth keeping.
# Purchases is excluded by default — it contains real receipts.
#
# Promotions uses a relaxed safety filter (no -label:important) because Gmail
# incorrectly auto-marks virtually all promotional emails as Important, which
# causes the default filter to block every single one from being deleted.
# Starred emails are still always protected.
ALL_CATEGORIES = [
    ("promotions",  "Promotions",            "category:promotions",                         True,  "-is:starred -in:trash"),
    ("social",      "Social",                "category:social",                             True,  None),
    ("updates",     "Updates",               "category:updates",                            True,  None),
    ("forums",      "Forums",                "category:forums",                             True,  None),
    ("marketing",   "Marketing (unsub)",     "unsubscribe",                                 True,  None),
    ("twitter",     "Twitter notifications", "from:twitter.com",                            True,  None),
    ("linkedin",    "LinkedIn notifications","from:linkedin.com OR from:e.linkedin.com",    True,  None),
    ("duolingo",    "Duolingo",              "from:duolingo.com",                           True,  None),
    # Inbox-targeted (off by default, enable with --include-inbox or --categories)
    ("inbox-promo", "Inbox – Promotions",    "in:inbox category:promotions",                False, "-is:starred -in:trash"),
    ("inbox-upd",   "Inbox – Updates",       "in:inbox category:updates",                   False, None),
    ("inbox-mkt",   "Inbox – Marketing",     "in:inbox unsubscribe",                        False, None),
    # Careful categories — off by default
    ("travel",      "Travel",                "category:travel",                             False, None),
    ("purchases",   "Purchases",             "category:purchases",                          False, None),
]

# ── Default safety exclusions appended to every query ─────────────────────────
SAFE_QUERY_EXCLUSIONS = "-is:starred -label:important -in:trash"


def authenticate():
    creds = None
    token_path = os.path.join(os.path.dirname(__file__), "token.pickle")
    creds_path = os.path.join(os.path.dirname(__file__), "credentials.json")

    if os.path.exists(token_path):
        with open(token_path, "rb") as f:
            creds = pickle.load(f)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(creds_path):
                raise FileNotFoundError(
                    "credentials.json not found.\n"
                    "Follow setup instructions in README.md to create it."
                )
            flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "wb") as f:
            pickle.dump(creds, f)

    return build("gmail", "v1", credentials=creds)


def build_query(base_query, safety_exclusions=None):
    exclusions = safety_exclusions if safety_exclusions is not None else SAFE_QUERY_EXCLUSIONS
    return f"({base_query}) {exclusions}"


def get_message_ids(service, query):
    """Return all message IDs matching a Gmail search query (handles pagination)."""
    ids = []
    page_token = None
    while True:
        params = {"userId": "me", "q": query, "maxResults": 500}
        if page_token:
            params["pageToken"] = page_token
        result = service.users().messages().list(**params).execute()
        messages = result.get("messages", [])
        ids.extend(m["id"] for m in messages)
        page_token = result.get("nextPageToken")
        if not page_token:
            break
    return ids


def trash_batch(service, ids):
    """Move up to 1000 message IDs to trash in one API call."""
    service.users().messages().batchModify(
        userId="me",
        body={"ids": ids, "addLabelIds": ["TRASH"], "removeLabelIds": []},
    ).execute()


def process_query(service, label, base_query, do_delete, safety_exclusions=None):
    query = build_query(base_query, safety_exclusions)
    print(f"\n[{label}]")
    print(f"  Query: {query}")
    print(f"  Fetching messages…", end="", flush=True)

    ids = get_message_ids(service, query)
    print(f" found {len(ids):,}")

    if not ids or not do_delete:
        return len(ids), 0

    trashed = 0
    chunk_size = 1000
    for i in range(0, len(ids), chunk_size):
        chunk = ids[i : i + chunk_size]
        trash_batch(service, chunk)
        trashed += len(chunk)
        print(f"  Trashed {trashed:,}/{len(ids):,}…")
        time.sleep(0.3)

    return len(ids), trashed


def main():
    parser = argparse.ArgumentParser(description="Gmail junk cleaner")
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Actually trash emails. Without this flag only a preview count is shown.",
    )
    parser.add_argument(
        "--include-inbox",
        action="store_true",
        help="Also clean promotional/marketing emails from the Primary inbox tab.",
    )
    parser.add_argument(
        "--categories",
        nargs="+",
        metavar="KEY",
        help="Run only these specific categories (use --list-categories to see keys).",
    )
    parser.add_argument(
        "--list-categories",
        action="store_true",
        help="Print all available category keys and exit.",
    )
    args = parser.parse_args()

    if args.list_categories:
        print("\nAvailable categories:\n")
        print(f"  {'KEY':<16} {'DEFAULT':<10} DESCRIPTION")
        print(f"  {'-'*16} {'-'*10} {'-'*30}")
        for key, label, _, default, _ in ALL_CATEGORIES:
            flag = "yes" if default else "no"
            print(f"  {key:<16} {flag:<10} {label}")
        print("\nPass keys to --categories to target specific ones, e.g.:")
        print("  python gmail_cleanup.py --delete --categories social twitter linkedin")
        return

    # Build the list of categories to run
    if args.categories:
        key_set = set(args.categories)
        selected = [c for c in ALL_CATEGORIES if c[0] in key_set]
        unknown = key_set - {c[0] for c in ALL_CATEGORIES}
        if unknown:
            print(f"Unknown category keys: {', '.join(unknown)}")
            print("Run with --list-categories to see valid keys.")
            return
    else:
        selected = [c for c in ALL_CATEGORIES if c[3]]
        if args.include_inbox:
            inbox_keys = {"inbox-promo", "inbox-upd", "inbox-mkt"}
            selected += [c for c in ALL_CATEGORIES if c[0] in inbox_keys]

    print("Authenticating with Gmail…")
    service = authenticate()
    print("Authenticated.")

    if not args.delete:
        print("\n*** DRY RUN — no emails will be deleted. Pass --delete to actually delete. ***")

    total_found = 0
    total_trashed = 0

    for key, label, base_query, _, safety_exclusions in selected:
        found, trashed = process_query(service, label, base_query, args.delete, safety_exclusions)
        total_found += found
        total_trashed += trashed

    print("\n" + "─" * 50)
    if args.delete:
        print(f"Total found:   {total_found:,}")
        print(f"Total trashed: {total_trashed:,}")
        print("\nEmails are in Trash — not permanently deleted.")
        print("Gmail auto-purges trash after 30 days, or empty it manually via Gmail → Trash → Empty Trash.")
    else:
        print(f"DRY RUN complete. Would trash ~{total_found:,} emails.")
        print("Run with --delete to actually trash them.")
        print("\nTip: Run with --list-categories to see all available categories.")


if __name__ == "__main__":
    main()
