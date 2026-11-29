"""One-time setup: lets the interview service act as one Skillaro Google account for scheduled interviews:
create Google Calendar events with Meet links, and store interview recordings in that account's Drive.

1. Google Cloud Console (console.cloud.google.com), signed in as the Skillaro Google account:
   - a project → APIs & Services → Library → enable "Google Calendar API" and "Google Drive API"
   - OAuth consent screen: External; add the Skillaro account as a test user (or publish the app)
   - Credentials → Create credentials → OAuth client ID → type "Desktop app" → copy the client ID and secret
2. Run (from the repo root), then sign in with the Skillaro Google account in the browser that opens:
     python3 scripts/google/authorize_calendar.py --client-id <ID> --client-secret <SECRET>
   It saves GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and GOOGLE_CALENDAR_REFRESH_TOKEN in infrastructure/.env
   and .env (both git-ignored). Restart the interview service afterwards.

Scopes: calendar.events (create and cancel events) and drive.file (only the files the app itself creates:
the recordings). Standard library only.
"""
import argparse
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import threading
import urllib.parse
import urllib.request
import webbrowser

SCOPE = "https://www.googleapis.com/auth/calendar.events https://www.googleapis.com/auth/drive.file"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_FILES = [os.path.join(ROOT, "infrastructure", ".env"), os.path.join(ROOT, ".env")]


def save(values: dict) -> None:
    for path in ENV_FILES:
        if not os.path.exists(path):
            continue
        text = open(path).read()
        added = []
        for key, value in values.items():
            line = f"{key}={value}"
            if re.search(rf"^{key}=.*$", text, flags=re.M):
                text = re.sub(rf"^{key}=.*$", line, text, flags=re.M)
            else:
                added.append(line)
        if added:
            text = text.rstrip("\n") + "\n\n# Google Calendar + Meet for scheduled interviews (scripts/google/authorize_calendar.py)\n" + "\n".join(added) + "\n"
        open(path, "w").write(text)
        print(f"Saved to {os.path.relpath(path, ROOT)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client-id", required=True)
    ap.add_argument("--client-secret", required=True)
    args = ap.parse_args()

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if query.get("state", [""])[0] != state:
                self.send_response(400); self.end_headers(); return
            result.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in result
            self.wfile.write(("<h2>Skillaro calendar access " + ("granted. You can close this tab.</h2>" if ok else
                              f"was not granted: {result.get('error', 'unknown')}</h2>")).encode())

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": args.client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    print("Opening Google sign-in. If no browser opens, visit:\n" + url)
    webbrowser.open(url)
    thread = threading.Thread(target=server.handle_request)
    thread.start(); thread.join(timeout=300); server.server_close()
    if "code" not in result:
        raise SystemExit(f"No access granted ({result.get('error', 'timed out')}).")

    data = urllib.parse.urlencode({"code": result["code"], "client_id": args.client_id,
                                   "client_secret": args.client_secret, "redirect_uri": redirect,
                                   "grant_type": "authorization_code", "code_verifier": verifier}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data)) as res:
        tokens = json.load(res)
    if "refresh_token" not in tokens:
        raise SystemExit("Google returned no refresh token. Remove Skillaro's access at myaccount.google.com/permissions and run again.")
    save({"GOOGLE_CLIENT_ID": args.client_id, "GOOGLE_CLIENT_SECRET": args.client_secret,
          "GOOGLE_CALENDAR_REFRESH_TOKEN": tokens["refresh_token"]})
    print("Done. Restart the interview service so it picks the values up.")


if __name__ == "__main__":
    main()
