"""Orquestrador: gera e publica UM episódio.

Uso:
  python -m pipeline.main                  # episódio completo + publicação
  python -m pipeline.main --sem-publicar   # gera o vídeo e para
  python -m pipeline.main --personagens    # só cria/atualiza as imagens de referência
  SIMULACAO=1 python -m pipeline.main      # teste sem gastar nada (sem chaves)
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import audio, imagens, montagem, publicar, roteiro, video
from .util import SAIDA, carregar_config, ler_estado, log, salvar_estado, simulacao


def _aguardar_horario(hhmm: str) -> None:
    """Gera antes e publica no minuto do pico. Se já passou, publica na hora."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    agora = datetime.now(ZoneInfo("America/Fortaleza"))
    h, m = map(int, hhmm.split(":"))
    alvo = agora.replace(hour=h, minute=m, second=0, microsecond=0)
    if alvo < agora - timedelta(hours=6):  # alvo é depois da meia-noite
        alvo += timedelta(days=1)
    espera = (alvo - agora).total_seconds()
    if espera <= 0 or simulacao():
        return
    log(f"Vídeo pronto. Aguardando até {hhmm} (Fortaleza) para publicar — {espera / 60:.0f} min")
    time.sleep(espera)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-publicar", action="store_true")
    ap.add_argument("--personagens", action="store_true")
    ap.add_argument("--publicar-as", default="", help="HH:MM no horário de Fortaleza; segura o vídeo pronto até lá")
    args = ap.parse_args()

    cfg = carregar_config()
    imagens.garantir_personagens(cfg)
    if args.personagens:
        log("Referências prontas em personagens/. Revise antes de rodar os episódios.")
        return 0

    estado = ler_estado()
    n = len(estado["episodios"]) + 1
    ep_id = f"ep{n:03d}"
    pasta = SAIDA / ep_id
    pasta.mkdir(parents=True, exist_ok=True)

    custo = video.custo_estimado(cfg)
    log(f"== Episódio {n} | custo estimado do vídeo: US$ {custo:.2f}")
    if custo > cfg["orcamento"]["max_usd_por_episodio"]:
        log("Estimativa acima de orcamento.max_usd_por_episodio. Nada foi gerado.")
        return 2

    arq_roteiro = pasta / "roteiro.json"
    if arq_roteiro.exists():  # retomada após falha: não paga o roteiro de novo
        rot = json.loads(arq_roteiro.read_text(encoding="utf-8"))
    else:
        rot = roteiro.gerar_roteiro(cfg, estado)
        arq_roteiro.write_text(json.dumps(rot, ensure_ascii=False, indent=2), encoding="utf-8")

    quadros = imagens.gerar_quadros(cfg, rot, pasta)
    clipes = video.gerar_clipes(cfg, rot, quadros, pasta, ep_id)
    faixas = audio.preparar_audio(cfg, rot, pasta)
    final = montagem.montar(cfg, clipes, faixas, pasta)

    publicacoes, falhou = [], False
    if not args.sem_publicar and args.publicar_as:
        _aguardar_horario(args.publicar_as)
    if not args.sem_publicar:
        for nome, func in (("youtube", publicar.publicar_youtube), ("tiktok", publicar.publicar_tiktok)):
            if not cfg["publicacao"][nome]["ativo"]:
                continue
            try:
                publicacoes.append(func(cfg, rot, final))
            except Exception as e:  # uma plataforma não derruba a outra
                falhou = True
                log(f"ERRO ao publicar no {nome}: {e}")
                publicacoes.append({"plataforma": nome, "erro": str(e)[:300]})

    if simulacao():
        log("Simulação concluída (estado da série não foi alterado).")
        return 0
    estado["episodios"].append({
        "numero": n, "titulo": rot["titulo"], "resumo": rot["resumo"],
        "data": time.strftime("%Y-%m-%d %H:%M"), "custo_kling_usd": round(custo, 2),
        "publicacoes": publicacoes,
    })
    salvar_estado(estado)
    return 1 if falhou else 0


if __name__ == "__main__":
    sys.exit(main())
