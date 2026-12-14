"""Etapa 3 — Animação das cenas (a única etapa paga).

Provedores (config: producao.video_provedor):
- atlas (padrão): Seedance 2.0 Mini pela Atlas Cloud — melhor qualidade pelo menor preço.
                  Troque `video_modelo_atlas` para usar outro modelo da mesma conta.
- kling:          Kling 3.0 pela API oficial (mais caro).

Cenas fora de `episodio.cenas_animadas` ganham movimento de câmera sobre a imagem (grátis).
Todas as cenas são enviadas de uma vez e depois acompanhadas até ficarem prontas.
"""
from __future__ import annotations

import base64
import subprocess
import time
from pathlib import Path

from .util import http, log, segredo, simulacao

KLING = "https://api-singapore.klingai.com"
ATLAS = "https://api.atlascloud.ai/api/v1/model"


# ----------------------------------------------------------------- custo
def custo_estimado(cfg: dict) -> float:
    ep, prod = cfg["episodio"], cfg["producao"]
    animadas = min(ep.get("cenas_animadas", ep["cenas"]), ep["cenas"])
    precos = cfg["orcamento"]["preco_video_usd_por_segundo"]
    if prod["video_provedor"] == "kling":
        chave = f"kling_{prod['video_resolucao']}_{'audio' if prod['audio']['modo'] == 'nativo' else 'mudo'}"
    else:
        chave = "atlas"
    return animadas * ep["segundos_por_cena"] * precos[chave]


def cenas_para_animar(cfg: dict, total: int) -> set[int]:
    """Prioridade: 1ª cena (gancho), última (gancho final), depois as do meio."""
    n = min(cfg["episodio"].get("cenas_animadas", total), total)
    ordem = [0, total - 1] + list(range(1, total - 1))
    return set(list(dict.fromkeys(ordem))[:n])


def _prompt_cena(cfg: dict, cena: dict) -> str:
    pers = {p["id"]: p for p in cfg["personagens"]}
    texto = f"{cena['prompt_video']} Style: {cfg['serie']['estilo_visual']}"
    if cfg["producao"]["audio"]["modo"] == "nativo" and cena["falas"]:
        dialogo = " ".join(
            f'{pers[f["personagem"]]["nome"]} ({pers[f["personagem"]]["voz"]}) says in Brazilian Portuguese: "{f["texto"]}".'
            for f in cena["falas"]
        )
        texto += f" Dialogue, lip-synced, in this order: {dialogo} Light ambient street-market sounds. No background music."
    elif cena["falas"]:
        quem = ", then ".join(pers[f["personagem"]]["nome"] for f in cena["falas"])
        texto += (f" The characters talk expressively with visible mouth movement and gestures ({quem} speaks). "
                  "Keep the characters' design exactly as in the first frame. No text on screen.")
    return texto[:2500]


# ----------------------------------------------------------------- etapa
def gerar_clipes(cfg: dict, roteiro: dict, quadros: list[Path], pasta: Path, ep_id: str) -> list[Path]:
    seg = cfg["episodio"]["segundos_por_cena"]
    destinos = [pasta / f"cena_{i:02d}.mp4" for i in range(1, len(quadros) + 1)]
    animar = cenas_para_animar(cfg, len(quadros))
    for k, (q, d) in enumerate(zip(quadros, destinos)):
        if (k not in animar or simulacao()) and not d.exists():
            _clipe_estatico(q, d, seg, k)
    if simulacao() or all(d.exists() for d in destinos):
        return destinos
    pendentes = [(i, cena, quadro, destino)
                 for i, (cena, quadro, destino) in enumerate(zip(roteiro["cenas"], quadros, destinos), 1)
                 if not destino.exists() and (i - 1) in animar]
    if cfg["producao"]["video_provedor"] == "kling":
        _kling(cfg, pendentes, seg, ep_id)
    else:
        _atlas(cfg, pendentes, seg)
    return destinos


# ----------------------------------------------------------------- Atlas Cloud (Seedance)
def _atlas(cfg: dict, pendentes: list, seg: int) -> None:
    cab = {"Authorization": f"Bearer {segredo('ATLASCLOUD_API_KEY')}", "Content-Type": "application/json"}
    modelo = cfg["producao"]["video_modelo_atlas"]
    tarefas: dict[str, Path] = {}
    for i, cena, quadro, destino in pendentes:
        corpo = {
            "model": modelo,
            "image": "data:image/png;base64," + base64.b64encode(quadro.read_bytes()).decode(),
            "prompt": _prompt_cena(cfg, cena),
            "duration": seg,
            "resolution": cfg["producao"]["video_resolucao"],
            "ratio": "9:16",
            "generate_audio": cfg["producao"]["audio"]["modo"] == "nativo",
            "watermark": False,
        }
        r = http("POST", f"{ATLAS}/generateVideo", headers=cab, json=corpo)
        dados = r.json() if r.content else {}
        info = dados.get("data", dados)
        if r.status_code not in (200, 201) or not info.get("id"):
            raise RuntimeError(f"Atlas recusou a cena {i}: {r.status_code} {r.text[:400]}")
        tarefas[info["id"]] = destino
        log(f"Vídeo: cena {i} enviada ({modelo}, tarefa {info['id']})")

    limite = time.time() + 40 * 60
    while tarefas:
        if time.time() > limite:
            raise RuntimeError(f"O vídeo demorou demais; tarefas pendentes: {list(tarefas)}")
        time.sleep(15)
        for tid in list(tarefas):
            dados = http("GET", f"{ATLAS}/prediction/{tid}", headers=cab).json()
            info = dados.get("data", dados)
            status = (info.get("status") or "").lower()
            if status in ("failed", "timeout", "canceled", "cancelled"):
                raise RuntimeError(f"Vídeo falhou na tarefa {tid}: {info.get('error') or info}")
            if status in ("completed", "succeeded", "success") and info.get("outputs"):
                saida = info["outputs"][0]
                url = saida if isinstance(saida, str) else saida.get("url")
                destino = tarefas.pop(tid)
                _baixar(url, destino, cab)
                log(f"Vídeo: {destino.name} pronto")


# ----------------------------------------------------------------- Kling
def _kling(cfg: dict, pendentes: list, seg: int, ep_id: str) -> None:
    cab = {"Authorization": f"Bearer {segredo('KLING_API_KEY')}", "Content-Type": "application/json"}
    audio = "native" if cfg["producao"]["audio"]["modo"] == "nativo" else "off"
    tarefas: dict[str, Path] = {}
    for i, cena, quadro, destino in pendentes:
        corpo = {
            "contents": [
                {"type": "prompt", "text": _prompt_cena(cfg, cena)},
                {"type": "first_frame", "url": base64.b64encode(quadro.read_bytes()).decode()},
            ],
            "settings": {"resolution": cfg["producao"]["video_resolucao"], "duration": seg,
                         "audio": audio, "multi_shot": False},
            "options": {"external_task_id": f"{ep_id}-c{i}-{int(time.time())}"},
        }
        r = http("POST", f"{KLING}/image-to-video/kling-3.0", headers=cab, json=corpo)
        dados = r.json()
        if r.status_code != 200 or dados.get("code") != 0:
            raise RuntimeError(f"Kling recusou a cena {i}: {r.status_code} {r.text[:400]}")
        tarefas[dados["data"]["id"]] = destino
        log(f"Kling: cena {i} enviada (tarefa {dados['data']['id']})")

    limite = time.time() + 40 * 60
    while tarefas:
        if time.time() > limite:
            raise RuntimeError(f"Kling demorou demais; tarefas pendentes: {list(tarefas)}")
        time.sleep(20)
        r = http("GET", f"{KLING}/tasks", headers=cab, params={"task_ids": ",".join(tarefas)})
        for t in r.json().get("data", []):
            if t["status"] == "failed":
                raise RuntimeError(f"Kling falhou na tarefa {t['id']}: {t.get('message')}")
            if t["status"] == "succeeded":
                url = next(o["url"] for o in t["outputs"] if o.get("type") == "video")
                destino = tarefas.pop(t["id"])
                _baixar(url, destino, cab)
                log(f"Kling: {destino.name} pronto")


# ----------------------------------------------------------------- comuns
def _baixar(url: str, destino: Path, cab: dict) -> None:
    r = http("GET", url, timeout=600)
    if r.status_code != 200:  # links com proteção de hotlink podem exigir o token
        r = http("GET", url, headers={"Authorization": cab["Authorization"]}, timeout=600)
    if r.status_code != 200:
        raise RuntimeError(f"Não consegui baixar o clipe: {r.status_code}")
    destino.write_bytes(r.content)


def _clipe_estatico(quadro: Path, destino: Path, seg: int, k: int) -> None:
    """Cena não animada (grátis): movimento de câmera sobre a imagem, alternando zoom e pan."""
    quadros = seg * 30
    if k % 2 == 0:  # aproxima devagar no centro
        mov = f"zoompan=z='1+0.10*on/{quadros}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'"
    else:           # desliza de leve na horizontal
        mov = f"zoompan=z=1.12:x='(iw-iw/zoom)*on/{quadros}':y='ih/2-ih/zoom/2'"
    subprocess.run([
        "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(quadro),
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
        "-vf", f"scale=1440:2560,{mov}:d=1:s=720x1280:fps=30",
        "-t", str(seg), "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(destino),
    ], check=True)
