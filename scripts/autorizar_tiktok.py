"""Rode UMA VEZ para obter o TIKTOK_REFRESH_TOKEN.

Pré-requisito: app criado em developers.tiktok.com com Login Kit + Content Posting API
(Direct Post ligado), escopos user.info.basic e video.publish, e uma Redirect URI cadastrada.

    python scripts/autorizar_tiktok.py
"""
import secrets
import urllib.parse
import webbrowser

import requests

client_key = input("Client Key: ").strip()
client_secret = input("Client Secret: ").strip()
redirect = input("Redirect URI cadastrada no app (exatamente igual): ").strip()
estado = secrets.token_urlsafe(16)
url = "https://www.tiktok.com/v2/auth/authorize/?" + urllib.parse.urlencode({
    "client_key": client_key, "scope": "user.info.basic,video.publish",
    "response_type": "code", "redirect_uri": redirect, "state": estado,
})
print("\nAbrindo o navegador. Entre na conta do TikTok onde os vídeos serão postados e autorize.")
webbrowser.open(url)
print(f"Se não abrir, copie este link:\n{url}\n")
print("Depois de autorizar, o navegador vai para a sua Redirect URI (pode até dar erro de página).")
volta = input("Cole aqui o endereço COMPLETO da barra do navegador: ").strip()
q = urllib.parse.parse_qs(urllib.parse.urlparse(volta).query)
if q.get("state", [""])[0] != estado:
    raise SystemExit("O 'state' não confere. Comece de novo.")

r = requests.post("https://open.tiktokapis.com/v2/oauth/token/", data={
    "client_key": client_key, "client_secret": client_secret, "code": q["code"][0],
    "grant_type": "authorization_code", "redirect_uri": redirect,
}, headers={"Content-Type": "application/x-www-form-urlencoded"})
dados = r.json()
if "refresh_token" not in dados:
    raise SystemExit(f"Erro: {dados}")
print("\nCadastre estes 3 secrets no GitHub:")
print(f"TIKTOK_CLIENT_KEY     = {client_key}")
print(f"TIKTOK_CLIENT_SECRET  = {client_secret}")
print(f"TIKTOK_REFRESH_TOKEN  = {dados['refresh_token']}")
