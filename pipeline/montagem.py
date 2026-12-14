"""Etapa 5 — Montagem final com ffmpeg: junta as cenas, aplica voz, música e legendas."""
from __future__ import annotations

import random
import subprocess
from pathlib import Path

from .util import RAIZ, log

LARG, ALT, FPS = 1080, 1920, 30
CORES = ["&H0000D7FF", "&H0066FF66", "&H00FFAA33", "&H00FF66CC", "&H0033CCFF"]  # BGR do ASS


def _tem_audio(arq: Path) -> bool:
    s = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", str(arq)], capture_output=True, text=True).stdout
    return bool(s.strip())


def _normalizar(clipe: Path, faixa: Path | None, seg: int, destino: Path) -> None:
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(clipe)]
    if faixa is not None:
        cmd += ["-i", str(faixa)]
        mapa_audio = "1:a"
    elif _tem_audio(clipe):
        mapa_audio = "0:a"
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        mapa_audio = "1:a"
    cmd += [
        "-map", "0:v", "-map", mapa_audio, "-t", str(seg),
        "-vf", f"scale={LARG}:{ALT}:force_original_aspect_ratio=increase,crop={LARG}:{ALT},fps={FPS},setsar=1",
        "-af", "aresample=48000,aformat=channel_layouts=stereo,apad",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", str(destino),
    ]
    subprocess.run(cmd, check=True)


def _ts(s: float) -> str:
    h, r = divmod(max(0.0, s), 3600)
    m, s = divmod(r, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _escrever_ass(cfg: dict, audios: list[dict], seg: int, destino: Path) -> None:
    nomes = {p["id"]: p["nome"] for p in cfg["personagens"]}
    cor = {p["id"]: CORES[i % len(CORES)] for i, p in enumerate(cfg["personagens"])}
    linhas = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {LARG}", f"PlayResY: {ALT}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV",
        "Style: Fala,DejaVu Sans,64,&H00FFFFFF,&H00000000,&H80000000,1,1,5,2,2,80,80,430",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Text",
    ]
    for n, cena in enumerate(audios):
        base = n * seg
        for ini, fim, fala in cena["legendas"]:
            texto = fala["texto"].replace("\n", " ").replace("{", "(").replace("}", ")")
            rotulo = "{\\c" + cor[fala["personagem"]] + "}" + nomes[fala["personagem"]] + ":{\\c&H00FFFFFF&}\\N"
            linhas.append(f"Dialogue: 0,{_ts(base + ini)},{_ts(base + fim)},Fala,{rotulo}{texto}")
    destino.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def montar(cfg: dict, clipes: list[Path], audios: list[dict], pasta: Path) -> Path:
    seg = cfg["episodio"]["segundos_por_cena"]
    partes = []
    for i, (clipe, a) in enumerate(zip(clipes, audios), 1):
        destino = pasta / f"norm_{i:02d}.mp4"
        _normalizar(clipe, a["faixa"], seg, destino)
        partes.append(destino)
    lista = pasta / "lista.txt"
    lista.write_text("".join(f"file '{p.name}'\n" for p in partes), encoding="utf-8")
    juntado = pasta / "juntado.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(lista), "-c", "copy", str(juntado)], check=True, cwd=pasta)

    total = seg * len(clipes)
    final = pasta / "final.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(juntado)]
    filtros_v = "null"
    if cfg["episodio"].get("legendas", True):
        ass = pasta / "legendas.ass"
        _escrever_ass(cfg, audios, seg, ass)
        filtros_v = f"ass={ass.name}"

    musicas = sorted((RAIZ / cfg["producao"]["musica_de_fundo"]).glob("*.mp3")) \
        if (RAIZ / cfg["producao"]["musica_de_fundo"]).is_dir() else []
    if musicas:
        musica = random.choice(musicas)
        log(f"Música de fundo: {musica.name}")
        vol = cfg["producao"]["volume_musica"]
        cmd += ["-stream_loop", "-1", "-i", str(musica)]
        filtro = (f"[0:v]{filtros_v}[v];"
                  f"[1:a]volume={vol},afade=t=out:st={total - 2}:d=2[m];"
                  f"[0:a][m]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5[a]")
    else:
        filtro = f"[0:v]{filtros_v}[v];[0:a]loudnorm=I=-14:TP=-1.5[a]"
    cmd += ["-filter_complex", filtro, "-map", "[v]", "-map", "[a]", "-t", str(total),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(final)]
    subprocess.run(cmd, check=True, cwd=pasta)
    for p in partes + [juntado]:
        p.unlink(missing_ok=True)
    log(f"Vídeo final: {final}")
    return final
