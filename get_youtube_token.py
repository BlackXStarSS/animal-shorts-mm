"""Run ONCE on your own computer to get YT_REFRESH_TOKEN.
1) pip install google-auth-oauthlib
2) Put your Google OAuth "Desktop app" client file next to this script as client_secret.json
3) python get_youtube_token.py  -> sign in with the channel's Google account
"""
from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file(
    "client_secret.json", scopes=["https://www.googleapis.com/auth/youtube.upload"])
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
print("\nYT_CLIENT_ID     =", creds.client_id)
print("YT_CLIENT_SECRET =", creds.client_secret)
print("YT_REFRESH_TOKEN =", creds.refresh_token)
print("\nPaste these three into GitHub: Settings -> Secrets and variables -> Actions -> New repository secret")
