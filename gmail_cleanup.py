"""
Gmail Cleanup Script
Deletes promotional/junk emails while preserving important ones.

Setup:
  pip install google-auth google-auth-oauthlib google-auth-httplib2 google-api-python-client
  Place credentials.json (from Google Cloud Console) in the same directory.

Usage:
  python gmail_cleanup.py            # dry run (preview only, no deletes)
  python gmail_cleanup.py --delete   # actually delete
  python gmail_cleanup.py --delete --batch-size 500
"""

import argparse
import time
import os
import pickle
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

# ── Scopes ────────────────────────────────────────────────────────────────────
# gmail.modify lets us trash messages. Use gmail.readonly for dry-run-only mode.
SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

# ── What to delete ────────────────────────────────────────────────────────────
DELETE_QUERIES = [
    # Gmail's built-in Promotions category
    "category:promotions",
    # Gmail's built-in Social category
    "category:social",
    # Gmail's built-in Updates category (newsletters, notifications)
    "category:updates",
    # Emails containing unsubscribe links (strong signal of marketing mail)
    "unsubscribe -is:starred",
    # Forum/list emails
    "category:forums",
]

# ── What to NEVER delete (safety net) ─────────────────────────────────────────
# Messages matching any of these are skipped even if a delete query matched them.
SAFE_LABELS = {"STARRED", "IMPORTANT", "INBOX"}  # INBOX = Primary tab
SAFE_QUERY_EXCLUSIONS = [
    # These are appended as exclusions to each delete query automatically.
    "-is:starred",
    "-label:important",
]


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


def get_message_ids(service, query, max_results=None):
    """Return all message IDs matching a Gmail search query."""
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
        if not page_token or (max_results and len(ids) >= max_results):
            break
    return ids[:max_results] if max_results else ids


def is_safe(service, msg_id):
    """Return True if a message has any label that marks it as important."""
    msg = service.users().messages().get(
        userId="me", id=msg_id, format="minimal"
    ).execute()
    labels = set(msg.get("labelIds", []))
    return bool(labels & SAFE_LABELS)


def trash_batch(service, ids):
    """Move a list of message IDs to trash using batchModify (faster than individual calls)."""
    service.users().messages().batchModify(
        userId="me",
        body={"ids": ids, "addLabelIds": ["TRASH"], "removeLabelIds": []},
    ).execute()


def build_query(base_query):
    """Add safety exclusions to a base query."""
    exclusions = " ".join(SAFE_QUERY_EXCLUSIONS)
    return f"({base_query}) {exclusions} -in:trash"


def main():
    parser = argparse.ArgumentParser(description="Gmail junk cleaner")
    parser.add_argument(
        "--delete",
        action="store_true",
        help="Actually delete (trash) emails. Without this flag, only a preview is shown.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=1000,
        help="Max emails to process per query (default: 1000). Use 0 for unlimited.",
    )
    parser.add_argument(
        "--skip-safe-check",
        action="store_true",
        help="Skip per-message safety label check (faster but less safe).",
    )
    args = parser.parse_args()

    max_per_query = args.batch_size if args.batch_size > 0 else None

    print("Authenticating with Gmail…")
    service = authenticate()
    print("Authenticated.\n")

    if not args.delete:
        print("*** DRY RUN — no emails will be deleted. Pass --delete to actually delete. ***\n")

    total_found = 0
    total_deleted = 0

    for base_query in DELETE_QUERIES:
        query = build_query(base_query)
        print(f"Searching: {query}")
        ids = get_message_ids(service, query, max_results=max_per_query)
        print(f"  Found {len(ids)} messages")
        total_found += len(ids)

        if not ids or not args.delete:
            continue

        # Filter out safe messages if requested
        to_delete = []
        if args.skip_safe_check:
            to_delete = ids
        else:
            print(f"  Checking {len(ids)} messages for important labels…", end="", flush=True)
            skipped = 0
            for msg_id in ids:
                if is_safe(service, msg_id):
                    skipped += 1
                else:
                    to_delete.append(msg_id)
                # Rate limit: Gmail API allows ~250 quota units/second
                time.sleep(0.005)
            print(f" done. Skipping {skipped} important messages.")

        if not to_delete:
            print("  Nothing to delete after safety check.")
            continue

        # Trash in chunks of 1000 (API limit for batchModify)
        chunk_size = 1000
        for i in range(0, len(to_delete), chunk_size):
            chunk = to_delete[i : i + chunk_size]
            trash_batch(service, chunk)
            total_deleted += len(chunk)
            print(f"  Trashed {min(i + chunk_size, len(to_delete))}/{len(to_delete)}…")
            time.sleep(0.5)  # brief pause between batches

        print(f"  Done with this query.\n")

    print("─" * 50)
    if args.delete:
        print(f"Total found:   {total_found}")
        print(f"Total trashed: {total_deleted}")
        print("\nEmails are in Trash (not permanently deleted yet).")
        print("Gmail auto-purges trash after 30 days, or you can empty it manually.")
    else:
        print(f"DRY RUN complete. Would process ~{total_found} messages.")
        print("Run with --delete to actually trash them.")


if __name__ == "__main__":
    main()
