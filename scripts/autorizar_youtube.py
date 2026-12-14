"""Rode UMA VEZ no seu computador para obter o YT_REFRESH_TOKEN.

Pré-requisito: no Google Cloud Console, crie credenciais OAuth do tipo
"App para computador" (Desktop app) e anote o Client ID e o Client Secret.

    python scripts/autorizar_youtube.py
"""
import http.server
import secrets
import urllib.parse
import webbrowser

import requests

PORTA = 8765
REDIRECT = f"http://127.0.0.1:{PORTA}"
ESCOPO = "https://www.googleapis.com/auth/youtube.upload"

client_id = input("Client ID: ").strip()
client_secret = input("Client Secret: ").strip()
estado = secrets.token_urlsafe(16)
url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
    "client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code",
    "scope": ESCOPO, "access_type": "offline", "prompt": "consent", "state": estado,
})
codigo = {}


class Receptor(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        if q.get("state", [""])[0] == estado and "code" in q:
            codigo["v"] = q["code"][0]
            msg = "Pronto! Pode fechar esta aba e voltar ao terminal."
        else:
            msg = "Algo deu errado. Tente de novo."
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(msg.encode())

    def log_message(self, *a):
        pass


print("\nAbrindo o navegador. Entre com a conta Google DONA do canal e autorize.\n")
webbrowser.open(url)
print(f"Se não abrir, copie este link:\n{url}\n")
srv = http.server.HTTPServer(("127.0.0.1", PORTA), Receptor)
while "v" not in codigo:
    srv.handle_request()

r = requests.post("https://oauth2.googleapis.com/token", data={
    "code": codigo["v"], "client_id": client_id, "client_secret": client_secret,
    "redirect_uri": REDIRECT, "grant_type": "authorization_code",
})
r.raise_for_status()
print("\nCadastre estes 3 secrets no GitHub:")
print(f"YT_CLIENT_ID      = {client_id}")
print(f"YT_CLIENT_SECRET  = {client_secret}")
print(f"YT_REFRESH_TOKEN  = {r.json()['refresh_token']}")
