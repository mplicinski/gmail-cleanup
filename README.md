# Gmail Cleanup Script

Automatically trashes promotional, social, and marketing emails while preserving anything starred or marked important.

> **Note on credentials:** Each user needs to create their own Google Cloud project and credentials. This is standard practice for personal Gmail tools — it keeps your email access under your own Google account and avoids the need for app-wide Google verification.

---

## Step 1 — Create Google Cloud credentials

### 1a. Enable the Gmail API

1. Go to [console.cloud.google.com](https://console.cloud.google.com) and make sure your project is selected in the dropdown at the top
2. In the left sidebar click **APIs & Services** → **Library**
3. Search for `Gmail API` and press Enter
4. Click the **Gmail API** result, then click the blue **Enable** button

### 1b. Configure the OAuth Consent Screen

*(Required before you can create credentials)*

1. Left sidebar → **APIs & Services** → **OAuth consent screen**
2. Select **External**, click **Create**
3. Fill in the required fields:
   - **App name**: anything, e.g. `Gmail Cleanup`
   - **User support email**: your Gmail address
   - **Developer contact email**: your Gmail address
4. Click **Save and Continue**
5. On the **Scopes** page, click **Add or Remove Scopes**
   - Scroll to the bottom of the panel and find the **Manually add scopes** text box
   - Paste in: `https://www.googleapis.com/auth/gmail.modify`
   - Click **Add to Table**, then **Update**
   - Click **Save and Continue**
6. On the **Test users** page:
   - Click **+ Add Users**
   - Enter your Gmail address
   - Click **Save and Continue**
7. Click **Back to Dashboard**

### 1c. Create OAuth Credentials

1. Left sidebar → **APIs & Services** → **Credentials**
2. Click **+ Create Credentials** (at the top) → **OAuth client ID**
3. For **Application type**, select **Desktop app**
4. Give it any name (e.g. `Gmail Cleanup Desktop`)
5. Click **Create**
6. A dialog appears — click **Download JSON**
7. Rename the downloaded file to exactly `credentials.json`
8. Move it into this folder (`gmail-cleanup/`)

---

## Step 2 — Set up a virtual environment

A virtual environment keeps the project's dependencies isolated from your system Python.

```bash
cd gmail-cleanup

# Create the virtual environment
python3 -m venv .venv

# Activate it (run this each time you open a new terminal)
source .venv/bin/activate
```

Your terminal prompt will change to show `(.venv)` confirming it's active.

To deactivate when you're done:
```bash
deactivate
```

---

## Step 3 — Install dependencies

With the virtual environment activated:

```bash
pip install -r requirements.txt
```

---

## Step 4 — Dry run first (preview, no deletes)

```bash
python gmail_cleanup.py
```

A browser tab will open automatically asking you to sign in with Google.

- You may see a warning **"Google hasn't verified this app"** — this is expected since it's your own personal app. Click **Advanced** → **Go to Gmail Cleanup (unsafe)** to proceed
- Grant the requested permissions
- The browser will say "The authentication flow has completed" — you can close it
- Back in the terminal the script will run the dry-run preview

After this first login, a `token.pickle` file is saved locally so you won't need to authorize again.

---

## Step 5 — Actually delete

```bash
python gmail_cleanup.py --delete
```

Emails are moved to **Trash**, not permanently deleted. Gmail auto-purges trash after 30 days, or you can go to Gmail → Trash → Empty Trash to do it immediately.

---

## Options

| Flag | Description |
|------|-------------|
| `--delete` | Actually trash emails (omit for dry run) |
| `--batch-size N` | Max emails per query category (default 1000, use 0 for unlimited) |
| `--skip-safe-check` | Skip per-message label check — faster but won't double-check for important labels |

---

## What gets deleted

| Category | Gmail query used |
|----------|-----------------|
| Promotions | `category:promotions` |
| Social | `category:social` |
| Updates / newsletters | `category:updates` |
| Marketing (unsubscribe link) | `unsubscribe` |
| Forums | `category:forums` |

## What is always kept

- Starred emails
- Emails marked Important
- Anything already in Trash

---

## Troubleshooting

**"Access blocked: app has not completed the Google verification process"**

This means the `gmail.modify` scope wasn't added to your OAuth consent screen. Fix:
1. Go to **APIs & Services** → **OAuth consent screen** → **Edit App**
2. Navigate to the **Scopes** page
3. Click **Add or Remove Scopes**
4. Scroll to the bottom and find the **Manually add scopes** text box
5. Paste `https://www.googleapis.com/auth/gmail.modify` and click **Add to Table**
6. Click **Update** → **Save and Continue** through the rest

**"Google hasn't verified this app" warning**

This is expected for personal apps. Click **Advanced** → **Go to [app name] (unsafe)** to proceed. Since you created the app yourself and are the only user, this is safe.

**Gmail API not showing scopes in the scope picker**

If you can't find Gmail scopes when browsing, use the **Manually add scopes** text box (at the bottom of the Add or Remove Scopes panel) and paste the scope URL directly.
