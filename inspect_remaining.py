"""
Inspect remaining emails by category — shows top senders and sample subjects.
Run this to understand what's left before refining the cleanup script.

Usage:
  python inspect_remaining.py
"""

import os
import pickle
from collections import Counter
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]

CATEGORIES = [
    ("Promotions",  "category:promotions -in:trash"),
    ("Updates",     "category:updates -in:trash"),
    ("Social",      "category:social -in:trash"),
    ("Travel",      "category:travel -in:trash"),
    ("Purchases",   "category:purchases -in:trash"),
    ("Inbox",       "in:inbox -in:trash"),
]

SAMPLE_SIZE = 50  # messages to fetch per category for analysis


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


def inspect_category(service, label, query, sample_size):
    # Get total count
    result = service.users().messages().list(
        userId="me", q=query, maxResults=1
    ).execute()
    total = result.get("resultSizeEstimate", 0)

    # Fetch a sample for analysis
    result = service.users().messages().list(
        userId="me", q=query, maxResults=sample_size
    ).execute()
    messages = result.get("messages", [])

    senders = Counter()
    subjects = []

    for msg in messages:
        detail = service.users().messages().get(
            userId="me", id=msg["id"], format="metadata",
            metadataHeaders=["From", "Subject"]
        ).execute()
        headers = detail.get("payload", {}).get("headers", [])
        from_raw = get_header(headers, "From")
        subject = get_header(headers, "Subject")

        # Extract just the email address or domain
        if "<" in from_raw:
            sender = from_raw.split("<")[-1].rstrip(">").strip()
        else:
            sender = from_raw.strip()

        domain = sender.split("@")[-1] if "@" in sender else sender
        senders[domain] += 1
        subjects.append(subject[:80])

    print(f"\n{'═' * 60}")
    print(f"  {label}  (~{total:,} total, sampled {len(messages)})")
    print(f"{'═' * 60}")
    print(f"\n  Top senders (by domain):")
    for domain, count in senders.most_common(10):
        print(f"    {count:>3}x  {domain}")
    print(f"\n  Sample subjects:")
    for s in subjects[:15]:
        print(f"    • {s}")


def main():
    print("Authenticating…")
    service = authenticate()
    print("Authenticated. Inspecting remaining emails…")

    for label, query in CATEGORIES:
        inspect_category(service, label, query, SAMPLE_SIZE)

    print(f"\n{'═' * 60}")
    print("Done. Use this output to refine DELETE_QUERIES in gmail_cleanup.py.")


if __name__ == "__main__":
    main()
