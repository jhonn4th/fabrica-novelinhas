"""Etapa 2 — Imagens.

Provedores:
- cloudflare (GRÁTIS): FLUX.2 [klein] no Cloudflare Workers AI, aceita até 4 imagens de referência.
- nanobanana (pago):   Nano Banana 2.1 na API do Gemini.

- Gera uma vez a imagem de referência de cada personagem (personagens/<id>.png).
- Para cada cena, gera o quadro inicial 9:16 a partir das referências, para manter
  os personagens iguais em todos os episódios.
"""
from __future__ import annotations

import base64
import io
from pathlib import Path

from .util import PERSONAGENS_DIR, http, log, segredo, simulacao

LARG, ALT = 720, 1280


# ------------------------------------------------------------- Cloudflare
def _cloudflare(cfg: dict, prompt: str, refs: list[Path], larg: int, alt: int, destino: Path) -> None:
    conta = segredo("CLOUDFLARE_ACCOUNT_ID")
    modelo = cfg["producao"]["imagem_modelo_cloudflare"]
    campos = {"prompt": (None, prompt), "width": (None, str(larg)), "height": (None, str(alt))}
    for i, ref in enumerate(refs[:4]):  # o modelo aceita até 4 referências menores que 512x512
        campos[f"input_image_{i}"] = (f"ref{i}.png", _reduzir(ref, 504), "image/png")
    r = http(
        "POST",
        f"https://api.cloudflare.com/client/v4/accounts/{conta}/ai/run/{modelo}",
        headers={"Authorization": f"Bearer {segredo('CLOUDFLARE_API_TOKEN')}"},
        files=campos,
        timeout=300,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Cloudflare {r.status_code}: {r.text[:400]}")
    imagem = r.json().get("result", {}).get("image")
    if not imagem:
        raise RuntimeError(f"Cloudflare não devolveu imagem: {r.text[:300]}")
    _salvar_png(base64.b64decode(imagem), destino)


def _reduzir(caminho: Path, lado: int) -> bytes:
    from PIL import Image
    img = Image.open(caminho).convert("RGB")
    img.thumbnail((lado, lado))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _salvar_png(dados: bytes, destino: Path) -> None:
    from PIL import Image
    Image.open(io.BytesIO(dados)).convert("RGB").save(destino, "PNG")


# ------------------------------------------------------------ Nano Banana
def _nanobanana(cfg: dict, prompt: str, refs: list[Path], proporcao: str, destino: Path) -> None:
    partes = [{"inline_data": {"mime_type": "image/png", "data": base64.b64encode(_reduzir(r, 1024)).decode()}}
              for r in refs]
    partes.append({"text": prompt})
    modelo = cfg["producao"]["imagem_modelo_nanobanana"]
    r = http(
        "POST",
        f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
        headers={"x-goog-api-key": segredo("GEMINI_API_KEY"), "content-type": "application/json"},
        json={"contents": [{"parts": partes}],
              "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": proporcao}}},
        timeout=300,
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:500]}")
    for cand in r.json().get("candidates", []):
        for p in cand.get("content", {}).get("parts", []):
            dado = p.get("inlineData") or p.get("inline_data")
            if dado:
                _salvar_png(base64.b64decode(dado["data"]), destino)
                return
    raise RuntimeError(f"Gemini não devolveu imagem (pode ter sido bloqueada): {r.text[:300]}")


def _gerar(cfg: dict, prompt: str, refs: list[Path], vertical: bool, destino: Path) -> None:
    if cfg["producao"]["imagem_provedor"] == "nanobanana":
        _nanobanana(cfg, prompt, refs, "9:16" if vertical else "1:1", destino)
    else:
        _cloudflare(cfg, prompt, refs, LARG if vertical else 1024, ALT if vertical else 1024, destino)


# ------------------------------------------------------------------ etapas
def garantir_personagens(cfg: dict) -> None:
    PERSONAGENS_DIR.mkdir(exist_ok=True)
    for p in cfg["personagens"]:
        destino = PERSONAGENS_DIR / f"{p['id']}.png"
        if destino.exists():
            continue
        log(f"Criando referência do personagem {p['nome']}")
        if simulacao():
            _placeholder(destino, p["nome"], (768, 768))
            continue
        prompt = (
            f"Character reference sheet, single character, full body, front view, neutral pose, "
            f"plain light background. Style: {cfg['serie']['estilo_visual']} "
            f"Character: {p['nome']}, {p['aparencia']}. Personality shows in expression: {p['personalidade']}."
        )
        _gerar(cfg, prompt, [], False, destino)


def gerar_quadros(cfg: dict, roteiro: dict, pasta: Path) -> list[Path]:
    pers = {p["id"]: p for p in cfg["personagens"]}
    quadros = []
    for i, cena in enumerate(roteiro["cenas"], 1):
        destino = pasta / f"cena_{i:02d}.png"
        quadros.append(destino)
        if destino.exists():
            continue
        log(f"Imagem da cena {i}")
        if simulacao():
            _placeholder(destino, f"Cena {i}\n{cena['acao']}", (LARG, ALT))
            continue
        ids = cena["personagens"][:4]
        refs = [PERSONAGENS_DIR / f"{pid}.png" for pid in ids]
        legenda = " ".join(
            f"Image {n} is {pers[pid]['nome']} ({pers[pid]['aparencia']})."
            for n, pid in enumerate(ids, 1 if cfg["producao"]["imagem_provedor"] == "nanobanana" else 0)
        )
        prompt = (
            f"{legenda} Keep each character exactly as in their reference image. "
            f"Style: {cfg['serie']['estilo_visual']} Scene: {cena['prompt_imagem']} "
            "Vertical 9:16 composition, characters in the center third, room at the bottom for subtitles, "
            "no text or letters in the image."
        )
        _gerar(cfg, prompt, refs, True, destino)
    return quadros


def _placeholder(destino: Path, texto: str, tamanho: tuple[int, int]) -> None:
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", tamanho, (255, 170, 60))
    d = ImageDraw.Draw(img)
    fonte = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 40)
    d.multiline_text((40, tamanho[1] // 3), texto, fill=(60, 20, 0), font=fonte, spacing=10)
    img.save(destino)
