"""Etapa 4 — Áudio e tempos de legenda.

modo "nativo":     a fala vem do próprio Kling; aqui só estimamos os tempos das legendas.
modo "gemini_tts": voz GRÁTIS do Gemini, fixa por personagem; monta a faixa de cada cena.
modo "elevenlabs": o mesmo, com vozes da ElevenLabs (pago).
"""
from __future__ import annotations

import base64
import re
import subprocess
import time
from pathlib import Path

from .util import http, log, segredo, simulacao

MODELO_TTS = "eleven_multilingual_v2"


def _duracao(arquivo: Path) -> float:
    s = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(arquivo)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(s)


def _tempos_estimados(falas: list[dict], seg: float) -> list[tuple[float, float, dict]]:
    """Distribui as falas pela cena proporcionalmente ao nº de palavras."""
    if not falas:
        return []
    palavras = [max(1, len(f["texto"].split())) for f in falas]
    util = seg - 0.6
    t, out = 0.3, []
    for f, p in zip(falas, palavras):
        dur = util * p / sum(palavras)
        out.append((t, t + dur, f))
        t += dur
    return out


def preparar_audio(cfg: dict, roteiro: dict, pasta: Path) -> list[dict]:
    """Devolve, por cena: {"faixa": Path|None, "legendas": [(ini, fim, fala)]}."""
    seg = cfg["episodio"]["segundos_por_cena"]
    modo = cfg["producao"]["audio"]["modo"]
    resultado = []
    for i, cena in enumerate(roteiro["cenas"], 1):
        if modo == "nativo":
            resultado.append({"faixa": None, "legendas": _tempos_estimados(cena["falas"], seg)})
        else:
            resultado.append(_cena_tts(cfg, cena, pasta, i, seg, modo))
    return resultado


# ------------------------------------------------------------ provedores
def _tts_gemini(cfg: dict, fala: dict, destino: Path) -> None:
    """Gemini TTS (grátis). Devolve PCM 16-bit; convertemos para WAV."""
    pers = {p["id"]: p for p in cfg["personagens"]}[fala["personagem"]]
    modelo = cfg["producao"]["audio"]["tts_modelo"]
    instrucao = f"Say in Brazilian Portuguese, as {pers['voz']}: "
    r = http(
        "POST",
        f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
        headers={"x-goog-api-key": segredo("GEMINI_API_KEY"), "content-type": "application/json"},
        json={
            "contents": [{"parts": [{"text": instrucao + fala["texto"]}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": pers.get("voz_gemini", "Puck")}}},
            },
        },
        tentativas=6,  # o plano grátis tem poucas chamadas por minuto; esperamos e tentamos de novo
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini TTS {r.status_code}: {r.text[:300]}")
    parte = r.json()["candidates"][0]["content"]["parts"][0]
    dado = parte.get("inlineData") or parte.get("inline_data")
    taxa = 24000
    m = re.search(r"rate=(\d+)", dado.get("mimeType", dado.get("mime_type", "")))
    if m:
        taxa = int(m.group(1))
    pcm = destino.with_suffix(".pcm")
    pcm.write_bytes(base64.b64decode(dado["data"]))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(taxa), "-ac", "1",
                    "-i", str(pcm), str(destino)], check=True)
    pcm.unlink()
    time.sleep(6)  # respeita o limite por minuto do plano grátis


def _tts_elevenlabs(cfg: dict, fala: dict, destino: Path) -> None:
    voz = {p["id"]: p.get("voz_elevenlabs_id", "") for p in cfg["personagens"]}[fala["personagem"]]
    if not voz:
        raise RuntimeError(f"Defina voz_elevenlabs_id de '{fala['personagem']}' no config.yaml")
    r = http(
        "POST",
        f"https://api.elevenlabs.io/v1/text-to-speech/{voz}?output_format=mp3_44100_128",
        headers={"xi-api-key": segredo("ELEVENLABS_API_KEY"), "content-type": "application/json"},
        json={"text": fala["texto"], "model_id": MODELO_TTS, "language_code": "pt"},
    )
    if r.status_code != 200:
        raise RuntimeError(f"ElevenLabs {r.status_code}: {r.text[:300]}")
    mp3 = destino.with_suffix(".mp3")
    mp3.write_bytes(r.content)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), str(destino)], check=True)
    mp3.unlink()


def _cena_tts(cfg: dict, cena: dict, pasta: Path, i: int, seg: float, modo: str) -> dict:
    sintetizar = _tts_elevenlabs if modo == "elevenlabs" else _tts_gemini
    arquivos = []
    for j, fala in enumerate(cena["falas"], 1):
        arq = pasta / f"cena_{i:02d}_fala_{j}.wav"
        if not arq.exists():
            if simulacao():
                dur = max(1.0, len(fala["texto"].split()) / 2.5)
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                                "-i", f"sine=frequency=440:duration={dur}", str(arq)], check=True)
            else:
                sintetizar(cfg, fala, arq)
            log(f"Voz: cena {i} fala {j}")
        arquivos.append((arq, fala, _duracao(arq)))
    if not arquivos:
        return {"faixa": None, "legendas": []}

    # Se as falas não cabem na cena, acelera um pouco (até 1,35x) em vez de cortar o final.
    pausa, margem = 0.25, 0.3
    total = sum(d for _, _, d in arquivos) + pausa * (len(arquivos) - 1)
    fator = min(1.35, max(1.0, total / (seg - 2 * margem)))
    if total / fator > seg - 2 * margem:
        log(f"  aviso: falas da cena {i} ({total:.1f}s) não cabem em {seg}s mesmo acelerando")

    legendas, entradas, filtros, t = [], [], [], margem
    for k, (arq, fala, dur) in enumerate(arquivos):
        dur /= fator
        legendas.append((t, t + dur, fala))
        entradas += ["-i", str(arq)]
        ms = int(t * 1000)
        filtros.append(f"[{k}:a]aresample=48000,atempo={fator:.3f},adelay={ms}|{ms}[a{k}]")
        t += dur + pausa
    mix = "".join(f"[a{k}]" for k in range(len(arquivos)))
    filtros.append(f"{mix}amix=inputs={len(arquivos)}:normalize=0,apad,atrim=0:{seg}[out]")
    faixa = pasta / f"cena_{i:02d}_voz.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *entradas, "-filter_complex", ";".join(filtros),
                    "-map", "[out]", "-ar", "48000", "-ac", "2", str(faixa)], check=True)
    return {"faixa": faixa, "legendas": legendas}
