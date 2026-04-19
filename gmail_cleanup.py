"""
Gmail Cleanup Script
Deletes promotional/junk emails while preserving important ones.

Setup:
  pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
  Place credentials.json (from Google Cloud Console) in the same directory.

Usage:
  python gmail_cleanup.py                    # dry run (preview only, no deletes)
  python gmail_cleanup.py --delete           # trash all junk categories
  python gmail_cleanup.py --delete --include-inbox  # also clean primary inbox
"""

import argparse
import time
import os
import pickle
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# ── Scopes ────────────────────────────────────────────────────────────────────
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

# ── Queries run by default (all mail, not just inbox) ─────────────────────────
DELETE_QUERIES = [
    ("Promotions",          "category:promotions"),
    ("Social",              "category:social"),
    ("Updates",             "category:updates"),
    ("Forums",              "category:forums"),
    ("Marketing (unsub)",   "unsubscribe"),
]

# ── Queries run only with --include-inbox ─────────────────────────────────────
# Targets promotional/marketing emails that landed in the Primary inbox tab.
INBOX_QUERIES = [
    ("Inbox – Promotions",  "in:inbox category:promotions"),
    ("Inbox – Updates",     "in:inbox category:updates"),
    ("Inbox – Marketing",   "in:inbox unsubscribe"),
]

# ── Safety exclusions appended to every query ─────────────────────────────────
# Starred and Important emails are never touched regardless of category.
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
                    "Follow the setup instructions in README.md to create it."
                )
            flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "wb") as f:
            pickle.dump(creds, f)

    return build("gmail", "v1", credentials=creds)


def build_query(base_query):
    return f"({base_query}) {SAFE_QUERY_EXCLUSIONS}"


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


def process_query(service, label, base_query, do_delete):
    query = build_query(base_query)
    print(f"\n[{label}]")
    print(f"  Query: {query}")
    print(f"  Fetching messages…", end="", flush=True)

    ids = get_message_ids(service, query)
    print(f" found {len(ids):,}")

    if not ids or not do_delete:
        return len(ids), 0

    trashed = 0
    chunk_size = 1000  # batchModify API limit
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
    args = parser.parse_args()

    print("Authenticating with Gmail…")
    service = authenticate()
    print("Authenticated.")

    if not args.delete:
        print("\n*** DRY RUN — no emails will be deleted. Pass --delete to actually delete. ***")

    queries = list(DELETE_QUERIES)
    if args.include_inbox:
        queries += INBOX_QUERIES

    total_found = 0
    total_trashed = 0

    for label, base_query in queries:
        found, trashed = process_query(service, label, base_query, args.delete)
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
        if not args.include_inbox:
            print("Run with --include-inbox to also clean the Primary inbox tab.")


if __name__ == "__main__":
    main()
