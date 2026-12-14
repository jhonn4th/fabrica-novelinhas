"""Utilidades comuns: configuração, caminhos, log, HTTP com retentativa."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests
import yaml

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "saida"
ESTADO = RAIZ / "estado" / "serie.json"
PERSONAGENS_DIR = RAIZ / "personagens"


def simulacao() -> bool:
    """SIMULACAO=1 roda tudo sem chamar APIs pagas (gera placeholders)."""
    return os.environ.get("SIMULACAO", "0") == "1"


def carregar_config() -> dict:
    with open(RAIZ / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def segredo(nome: str) -> str:
    valor = os.environ.get(nome, "").strip()
    if not valor and not simulacao():
        raise RuntimeError(
            f"Variável {nome} não definida. Cadastre-a em Settings > Secrets do GitHub "
            f"(ou exporte no terminal ao rodar localmente)."
        )
    return valor


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def http(metodo: str, url: str, tentativas: int = 4, **kw) -> requests.Response:
    """Requisição com retentativa em erro de rede, 429 e 5xx."""
    kw.setdefault("timeout", 120)
    ultimo = None
    for i in range(tentativas):
        try:
            r = requests.request(metodo, url, **kw)
            if r.status_code == 429 or r.status_code >= 500:
                ultimo = RuntimeError(f"{r.status_code}: {r.text[:300]}")
            else:
                return r
        except requests.RequestException as e:
            ultimo = e
        espera = 5 * (2 ** i)
        log(f"  falha em {url} ({ultimo}); tentando de novo em {espera}s")
        time.sleep(espera)
    raise RuntimeError(f"Desisti de {url}: {ultimo}")


def ler_estado() -> dict:
    if ESTADO.exists():
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    return {"episodios": []}


def salvar_estado(estado: dict) -> None:
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(estado, ensure_ascii=False, indent=2), encoding="utf-8")
