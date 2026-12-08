"""À lancer UNE fois sur ton ordinateur pour obtenir le refresh token YouTube.

1. Télécharge le fichier OAuth « Desktop app » depuis Google Cloud Console -> client_secret.json
2. pip install google-auth-oauthlib
3. python scripts/get_youtube_token.py client_secret.json
4. Connecte-toi avec le compte Google qui possède la chaîne, accepte.
5. Copie les 3 valeurs affichées dans les secrets GitHub du dépôt.
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

path = sys.argv[1] if len(sys.argv) > 1 else "client_secret.json"
flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
info = json.load(open(path))["installed"]
print("\nSecrets à ajouter dans GitHub (Settings > Secrets and variables > Actions) :\n")
print("YT_CLIENT_ID     =", info["client_id"])
print("YT_CLIENT_SECRET =", info["client_secret"])
print("YT_REFRESH_TOKEN =", creds.refresh_token)
