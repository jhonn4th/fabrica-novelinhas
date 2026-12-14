"""Etapa 1 — Roteiro do episódio com o Claude (API da Anthropic)."""
from __future__ import annotations

import json
import re

from .util import http, log, segredo, simulacao

FORMATOS = [
    "fofoca que sai do controle",
    "mal-entendido engraçado",
    "competição entre bancas",
    "paquera desajeitada (leve, sem traição)",
    "visita inesperada na feira",
    "plano mirabolante para vender mais",
    "choque cultural Ceará x São Paulo",
    "conselho torto que dá certo por acaso",
    "festa ou data comemorativa na feira",
    "problema coletivo que todos resolvem juntos",
]

SISTEMA = """Você é roteirista de uma novelinha animada curta (Shorts/TikTok) em português do Brasil.
Escreva episódios ORIGINAIS, com humor, ritmo rápido, gancho nos 2 primeiros segundos e
um gancho final para o próximo episódio. Respeite rigorosamente as regras de conteúdo.
Responda SOMENTE com um JSON válido, sem texto antes ou depois."""


def _prompt(cfg: dict, estado: dict) -> str:
    serie, ep = cfg["serie"], cfg["episodio"]
    n = len(estado["episodios"]) + 1
    formato = FORMATOS[(n - 1) % len(FORMATOS)]
    seg = ep["segundos_por_cena"]
    max_palavras = int(seg * 2.2)
    anteriores = "\n".join(
        f"- Ep {e['numero']}: {e['titulo']} — {e['resumo']}" for e in estado["episodios"][-15:]
    ) or "(nenhum; este é o piloto — apresente os personagens)"
    personagens = "\n".join(
        f"- id={p['id']} | {p['nome']}: {p['aparencia']}. Personalidade: {p['personalidade']}. Voz: {p['voz']}"
        for p in cfg["personagens"]
    )
    regras = "\n".join(f"- {r}" for r in serie["regras_de_conteudo"])
    return f"""SÉRIE: {serie['nome']}
PREMISSA: {serie['premissa']}
ESTILO VISUAL: {serie['estilo_visual']}
REGRAS DE CONTEÚDO:
{regras}

PERSONAGENS:
{personagens}

EPISÓDIOS ANTERIORES (não repita tramas, piadas nem títulos; dê continuidade):
{anteriores}

TAREFA: escreva o episódio {n}. Formato desta vez: "{formato}".
- Exatamente {ep['cenas']} cenas de {seg} segundos cada.
- Cada cena: no máximo 2 personagens falando e no máximo {max_palavras} palavras de fala somadas.
- "prompt_imagem": descrição em INGLÊS do quadro inicial da cena (enquadramento vertical 9:16,
  quem aparece, pose, expressão, cenário). Não descreva a aparência fixa dos personagens: cite só o nome.
- "prompt_video": descrição em INGLÊS do movimento e da câmera durante a cena (sem falas).

Formato do JSON:
{{
  "titulo": "até 70 caracteres, curioso, sem clickbait enganoso",
  "resumo": "1 a 2 frases do que aconteceu (para memória da série)",
  "descricao": "2 a 3 linhas para a descrição do vídeo",
  "hashtags": ["#exemplo", "..."],
  "cenas": [
    {{
      "personagens": ["id1", "id2"],
      "cenario": "onde acontece",
      "acao": "o que acontece, em português",
      "falas": [{{"personagem": "id1", "texto": "fala curta"}}],
      "prompt_imagem": "...",
      "prompt_video": "..."
    }}
  ]
}}"""


def _extrair_json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto, re.S)
    if not m:
        raise ValueError("Roteirista não devolveu JSON")
    return json.loads(m.group(0))


def _validar(r: dict, cfg: dict) -> None:
    ids = {p["id"] for p in cfg["personagens"]}
    if len(r["cenas"]) != cfg["episodio"]["cenas"]:
        raise ValueError(f"Esperava {cfg['episodio']['cenas']} cenas, veio {len(r['cenas'])}")
    for c in r["cenas"]:
        for f in c["falas"]:
            if f["personagem"] not in ids:
                raise ValueError(f"Personagem desconhecido: {f['personagem']}")


def _chamar_gemini(cfg: dict, prompt: str) -> str:
    modelo = cfg["producao"]["roteiro_modelo_gemini"]
    r = http(
        "POST",
        f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent",
        headers={"x-goog-api-key": segredo("GEMINI_API_KEY"), "content-type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": SISTEMA}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 1.0},
        },
    )
    if r.status_code != 200:
        raise RuntimeError(f"Gemini {r.status_code}: {r.text[:500]}")
    partes = r.json()["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in partes)


def _chamar_claude(cfg: dict, prompt: str) -> str:
    r = http(
        "POST",
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": segredo("ANTHROPIC_API_KEY"),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": cfg["producao"]["roteiro_modelo_claude"],
            "max_tokens": 4000,
            "system": SISTEMA,
            "messages": [{"role": "user", "content": prompt}],
        },
    )
    if r.status_code != 200:
        raise RuntimeError(f"Anthropic {r.status_code}: {r.text[:500]}")
    return "".join(b.get("text", "") for b in r.json()["content"])


def gerar_roteiro(cfg: dict, estado: dict) -> dict:
    if simulacao():
        return _roteiro_simulado(cfg)
    chamar = _chamar_claude if cfg["producao"]["roteiro_provedor"] == "claude" else _chamar_gemini
    prompt = _prompt(cfg, estado)
    erro = None
    for tentativa in range(3):
        texto = chamar(cfg, prompt)
        try:
            roteiro = _extrair_json(texto)
            _validar(roteiro, cfg)
            log(f"Roteiro: {roteiro['titulo']}")
            return roteiro
        except (ValueError, KeyError, json.JSONDecodeError) as e:
            erro = e
            log(f"  roteiro inválido ({e}), pedindo de novo")
    raise RuntimeError(f"Não consegui um roteiro válido: {erro}")


def _roteiro_simulado(cfg: dict) -> dict:
    ids = [p["id"] for p in cfg["personagens"]]
    cenas = []
    falas_exemplo = [
        "Oxe, quem mexeu no meu caixote?",
        "Fui eu não, juro pela minha castanha!",
        "Meu filho, a pressa é inimiga da fruta madura.",
        "Gente, isso aqui vai bombar no meu perfil!",
    ]
    for i in range(cfg["episodio"]["cenas"]):
        a, b = ids[i % len(ids)], ids[(i + 1) % len(ids)]
        cenas.append({
            "personagens": [a, b],
            "cenario": "banca da feira",
            "acao": f"Cena {i + 1} de teste",
            "falas": [
                {"personagem": a, "texto": falas_exemplo[i % 4]},
                {"personagem": b, "texto": falas_exemplo[(i + 1) % 4]},
            ],
            "prompt_imagem": f"{a} and {b} at a market stall, vertical frame",
            "prompt_video": "slow push-in, characters gesture while talking",
        })
    return {
        "titulo": "O mistério do caixote sumido (TESTE)",
        "resumo": "Episódio de teste gerado em modo simulação.",
        "descricao": "Episódio de teste.",
        "hashtags": ["#teste"],
        "cenas": cenas,
    }
