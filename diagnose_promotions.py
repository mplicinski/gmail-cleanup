"""
Deep diagnosis of remaining promotion emails.
Checks why emails are escaping the cleanup script.

Usage:
  python diagnose_promotions.py
"""

import os
import pickle
from collections import Counter
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

QUERIES_TO_CHECK = [
    ("Promotions (all)",            "category:promotions -in:trash"),
    ("Promotions – blocked by Important label", "category:promotions -in:trash label:important"),
    ("Promotions – blocked by Starred",         "category:promotions -in:trash is:starred"),
    ("Promotions – should be caught",           "category:promotions -in:trash -label:important -is:starred"),
    ("Inbox promo (no category tag)",           "in:inbox -category:promotions -category:updates -category:social -in:trash unsubscribe -label:important -is:starred"),
]

SAMPLE_SIZE = 100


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
            flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "wb") as f:
            pickle.dump(creds, f)
    return build("gmail", "v1", credentials=creds)


def get_header(headers, name):
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def count_query(service, query):
    result = service.users().messages().list(userId="me", q=query, maxResults=1).execute()
    return result.get("resultSizeEstimate", 0)


def sample_query(service, query, n):
    result = service.users().messages().list(userId="me", q=query, maxResults=n).execute()
    return result.get("messages", [])


def analyze(service, label, query):
    count = count_query(service, query)
    messages = sample_query(service, query, SAMPLE_SIZE)

    senders = Counter()
    labels_seen = Counter()

    for msg in messages:
        detail = service.users().messages().get(
            userId="me", id=msg["id"], format="metadata",
            metadataHeaders=["From", "Subject"]
        ).execute()
        headers = detail.get("payload", {}).get("headers", [])
        from_raw = get_header(headers, "From")
        msg_labels = detail.get("labelIds", [])

        if "<" in from_raw:
            sender = from_raw.split("<")[-1].rstrip(">").strip()
        else:
            sender = from_raw.strip()
        domain = sender.split("@")[-1] if "@" in sender else sender
        senders[domain] += 1

        for lbl in msg_labels:
            labels_seen[lbl] += 1

    print(f"\n{'─' * 60}")
    print(f"  {label}")
    print(f"  Estimated count: {count:,}  |  Sampled: {len(messages)}")
    print(f"{'─' * 60}")
    if senders:
        print("  Top sender domains:")
        for domain, cnt in senders.most_common(15):
            print(f"    {cnt:>3}x  {domain}")
    if labels_seen:
        print("  Labels present in sample:")
        for lbl, cnt in labels_seen.most_common(10):
            print(f"    {cnt:>3}x  {lbl}")


def main():
    print("Authenticating…")
    service = authenticate()
    print("Authenticated.\n")

    for label, query in QUERIES_TO_CHECK:
        analyze(service, label, query)

    # Also count promotions that have already been trashed (sanity check)
    trashed = count_query(service, "category:promotions in:trash")
    print(f"\n{'─' * 60}")
    print(f"  Promotions already in Trash: ~{trashed:,}")
    print(f"{'─' * 60}")
    print("\nDone.")


if __name__ == "__main__":
    main()
