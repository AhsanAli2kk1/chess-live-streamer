"""Run ONCE on your own computer to get a refresh token that is allowed to create live broadcasts.

  pip install google-auth-oauthlib
  python scripts/get_refresh_token.py client_secret.json

Log in with the Google account that owns the YouTube channel (pick the right channel if asked).
Copy the printed refresh token into the GitHub secret YT_LIVE_REFRESH_TOKEN.
"""
import sys
from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file(sys.argv[1], scopes=["https://www.googleapis.com/auth/youtube"])
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
print("\nYT_LIVE_REFRESH_TOKEN =", creds.refresh_token)
print("YT_CLIENT_ID =", creds.client_id)
print("YT_CLIENT_SECRET =", creds.client_secret)
