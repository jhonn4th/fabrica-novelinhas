"""Etapa 6 — Publicação no YouTube (Data API v3) e no TikTok (Content Posting API).

ATENÇÃO (regras das plataformas, não do código):
- YouTube: projeto de API não auditado publica sempre como PRIVADO (trava não tem recurso).
- TikTok: app não auditado só publica como SELF_ONLY e a conta precisa estar privada.
Veja o README, seção "Liberar publicação pública".
"""
from __future__ import annotations

import time
from pathlib import Path

from .util import http, log, segredo, simulacao


# ----------------------------------------------------------------- YouTube
def _token_google() -> str:
    r = http("POST", "https://oauth2.googleapis.com/token", data={
        "client_id": segredo("YT_CLIENT_ID"),
        "client_secret": segredo("YT_CLIENT_SECRET"),
        "refresh_token": segredo("YT_REFRESH_TOKEN"),
        "grant_type": "refresh_token",
    })
    if r.status_code != 200:
        raise RuntimeError(f"Google OAuth {r.status_code}: {r.text[:300]}")
    return r.json()["access_token"]


def publicar_youtube(cfg: dict, roteiro: dict, video: Path) -> dict:
    yt = cfg["publicacao"]["youtube"]
    tags = [h.lstrip("#") for h in roteiro["hashtags"] + cfg["publicacao"]["hashtags_fixas"]]
    titulo = roteiro["titulo"][:90] + " #Shorts"
    descricao = (f"{roteiro['descricao']}\n\n{cfg['serie']['nome']} — novelinha animada feita com IA.\n\n"
                 + " ".join(roteiro["hashtags"] + cfg["publicacao"]["hashtags_fixas"]))
    if simulacao():
        log(f"[simulação] YouTube: publicaria '{titulo}'")
        return {"plataforma": "youtube", "simulado": True}
    meta = {
        "snippet": {"title": titulo, "description": descricao[:4900], "tags": tags[:30],
                    "categoryId": yt["categoria_id"], "defaultLanguage": "pt-BR",
                    "defaultAudioLanguage": "pt-BR"},
        "status": {"privacyStatus": yt["privacidade"], "selfDeclaredMadeForKids": yt["made_for_kids"],
                   "containsSyntheticMedia": True},
    }
    token = _token_google()
    tamanho = video.stat().st_size
    r = http("POST",
             "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
             headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
                      "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(tamanho)},
             json=meta)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube init {r.status_code}: {r.text[:400]}")
    r = http("PUT", r.headers["Location"], data=video.read_bytes(), timeout=1800,
             headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"YouTube upload {r.status_code}: {r.text[:400]}")
    dados = r.json()
    priv = dados.get("status", {}).get("privacyStatus")
    log(f"YouTube: https://youtube.com/shorts/{dados['id']} (privacidade: {priv})")
    if priv != yt["privacidade"]:
        log("  aviso: o YouTube travou o vídeo como privado — projeto de API ainda não auditado.")
    return {"plataforma": "youtube", "id": dados["id"], "privacidade": priv}


# ------------------------------------------------------------------ TikTok
TT = "https://open.tiktokapis.com/v2"


def _token_tiktok() -> str:
    r = http("POST", f"{TT}/oauth/token/", data={
        "client_key": segredo("TIKTOK_CLIENT_KEY"),
        "client_secret": segredo("TIKTOK_CLIENT_SECRET"),
        "grant_type": "refresh_token",
        "refresh_token": segredo("TIKTOK_REFRESH_TOKEN"),
    }, headers={"Content-Type": "application/x-www-form-urlencoded"})
    dados = r.json()
    if "access_token" not in dados:
        raise RuntimeError(f"TikTok OAuth: {r.text[:300]}")
    if dados.get("refresh_token") and dados["refresh_token"] != segredo("TIKTOK_REFRESH_TOKEN"):
        log("  aviso: o TikTok emitiu um refresh token novo; atualize o secret TIKTOK_REFRESH_TOKEN.")
    return dados["access_token"]


def publicar_tiktok(cfg: dict, roteiro: dict, video: Path) -> dict:
    legenda = f"{roteiro['titulo']} " + " ".join(roteiro["hashtags"] + cfg["publicacao"]["hashtags_fixas"])
    if simulacao():
        log(f"[simulação] TikTok: publicaria '{legenda[:60]}…'")
        return {"plataforma": "tiktok", "simulado": True}
    token = _token_tiktok()
    cab = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}

    info = http("POST", f"{TT}/post/publish/creator_info/query/", headers=cab).json()
    opcoes = info.get("data", {}).get("privacy_level_options", [])
    privacidade = cfg["publicacao"]["tiktok"]["privacidade"]
    if privacidade not in opcoes:
        log(f"  aviso: privacidade {privacidade} indisponível ({opcoes}); usando SELF_ONLY")
        privacidade = "SELF_ONLY"

    tamanho = video.stat().st_size
    if tamanho > 64 * 1024 * 1024:
        raise RuntimeError("Vídeo maior que 64 MB; reduza a qualidade ou implemente upload em partes.")
    r = http("POST", f"{TT}/post/publish/video/init/", headers=cab, json={
        "post_info": {"title": legenda[:2200], "privacy_level": privacidade,
                      "disable_duet": False, "disable_comment": False, "disable_stitch": False,
                      "is_aigc": True},
        "source_info": {"source": "FILE_UPLOAD", "video_size": tamanho,
                        "chunk_size": tamanho, "total_chunk_count": 1},
    })
    dados = r.json()
    if dados.get("error", {}).get("code") not in (None, "ok"):
        raise RuntimeError(f"TikTok init: {dados['error']}")
    pub_id, url = dados["data"]["publish_id"], dados["data"]["upload_url"]
    r = http("PUT", url, data=video.read_bytes(), timeout=1800, headers={
        "Content-Type": "video/mp4", "Content-Range": f"bytes 0-{tamanho - 1}/{tamanho}"})
    if r.status_code not in (200, 201):
        raise RuntimeError(f"TikTok upload {r.status_code}: {r.text[:300]}")

    for _ in range(40):
        time.sleep(15)
        st = http("POST", f"{TT}/post/publish/status/fetch/", headers=cab,
                  json={"publish_id": pub_id}).json().get("data", {})
        status = st.get("status")
        if status == "PUBLISH_COMPLETE":
            log(f"TikTok: publicado (privacidade: {privacidade})")
            return {"plataforma": "tiktok", "publish_id": pub_id, "privacidade": privacidade}
        if status == "FAILED":
            raise RuntimeError(f"TikTok falhou: {st.get('fail_reason')}")
    raise RuntimeError("TikTok não confirmou a publicação a tempo")
