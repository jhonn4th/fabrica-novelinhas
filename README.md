# Fábrica de Novelinhas 🍓🥥

Pipeline automático que **escreve, ilustra, anima, monta e publica** episódios de uma
novelinha animada com IA no YouTube Shorts e no TikTok, 1 vez por dia, rodando de graça
no GitHub Actions.

```
config.yaml (série + personagens)
   │
   ├─ 1. Roteiro ........ Gemini Flash (GRÁTIS) — lê o histórico para não repetir tramas
   ├─ 2. Imagens ........ FLUX.2 [klein] no Cloudflare Workers AI (GRÁTIS) — um quadro 9:16
   │                      por cena, sempre a partir das referências fixas dos personagens
   ├─ 3. Animação ....... Seedance 2.0 Mini na Atlas Cloud (PAGO, o mais barato com boa
   │                      qualidade) nas cenas escolhidas; as demais ganham
   │                      movimento de câmera sobre a imagem (grátis)
   ├─ 4. Voz ............ Gemini TTS (GRÁTIS) — uma voz fixa por personagem
   ├─ 5. Montagem ....... ffmpeg (GRÁTIS) — 1080x1920, legendas, música, volume -14 LUFS
   └─ 6. Publicação ..... YouTube + TikTok (GRÁTIS) — marcado como conteúdo de IA
```

Roda sozinho 1 vez por dia, às 20:30, no GitHub Actions (grátis). **Só a animação é paga**, porque não existe
API de vídeo gratuita que permita uso comercial. Alternativas pagas continuam no código
(Claude para roteiro, Nano Banana para imagem, Kling para vídeo, ElevenLabs ou áudio nativo para voz):
basta trocar o provedor no `config.yaml`.

---

## ⚠️ Leia antes de ligar

**1. Custo (só a animação).** 1 episódio por dia, 4 cenas × 10 s em 720p, Seedance 2.0 Mini
(~US$ 0,056 por segundo na Atlas Cloud, dez/2026):

| `cenas_animadas` | Por dia | Por semana | Por mês (30 dias) |
|---|---|---|---|
| 4 (todas) — **padrão** | US$ 2,24 | US$ 15,68 | US$ 67,20 |
| 2 (gancho inicial e final) | US$ 1,12 | US$ 7,84 | US$ 33,60 |
| 1 (só o gancho inicial) | US$ 0,56 | US$ 3,92 | US$ 16,80 |
| 0 (só movimento de câmera) | US$ 0 | US$ 0 | US$ 0 |

A trava `orcamento.max_usd_por_episodio` impede que um episódio passe do limite. Para usar o
Kling no lugar, mude `video_provedor: kling` e cadastre `KLING_API_KEY` (≈ 50% mais caro).

**Limites dos planos grátis.** O Gemini grátis aceita poucas chamadas por minuto (o pipeline
espera entre as vozes) e usa os textos enviados para melhorar os produtos do Google. O Cloudflare
grátis dá 10.000 "neurons" por dia; 1 episódio usa ~4 imagens/dia. Se a cota faltar
(erro 429 no log), troque `imagem_modelo_cloudflare` para `@cf/black-forest-labs/flux-2-klein-4b`,
que é mais leve.

**2. Publicação pública depende de auditoria das plataformas.**
- **YouTube:** enquanto o seu projeto de API não for auditado, **todo vídeo enviado fica travado
  como privado**, sem possibilidade de recurso. Peça a auditoria pelo formulário
  "YouTube API Services – Audit and Quota Extension".
- **TikTok:** app não auditado só posta como **"somente eu"**, e a conta precisa estar privada.
  A auditoria do TikTok avalia se o app dá ao criador controle e pré-visualização do que é
  postado — uma publicação 100% automática pode não passar.
- **Alternativa:** serviços de postagem já auditados (ex.: Blotato, Windsor.ai) publicam em modo
  público desde o primeiro dia; dá para trocar o módulo `pipeline/publicar.py` por um deles.

**3. Monetização.** O YouTube não paga canais com vídeos genéricos/repetitivos feitos em série,
e a punição vale para o canal inteiro. O pipeline reduz esse risco (história contínua, formatos
que se revezam, personagens próprios, regras de conteúdo), mas 4 vídeos/dia sem revisão humana
continua sendo o perfil que a plataforma vigia. Se o canal for barrado, reduza a frequência e
passe a revisar antes de publicar (modo `sem-publicar`).

**4. Público infantil.** Se o seu público forem crianças, a lei obriga marcar
`made_for_kids: true` no `config.yaml` (isso desliga comentários e anúncios personalizados).

**5. Voz x boca.** No modo grátis (`gemini_tts`) a voz é ótima e fixa por personagem, mas a boca
do personagem só se mexe de forma genérica (sem sincronia exata). Se quiser sincronia, use
`audio.modo: nativo` (o modelo de vídeo gera a fala; teste antes a qualidade do português).

---

## Passo a passo

### 1) Criar as chaves de API (≈ 1 hora)

| Secret no GitHub | Onde conseguir |
|---|---|
| `GEMINI_API_KEY` | aistudio.google.com/apikey — **grátis, sem cartão** (roteiro + vozes) |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | dash.cloudflare.com — **grátis, sem cartão** (imagens) |
| `ATLASCLOUD_API_KEY` | atlascloud.ai/console/api-keys — **pago** (pré-pago, por segundo de vídeo) |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | Veja o passo 2 (grátis) |
| `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET`, `TIKTOK_REFRESH_TOKEN` | Veja o passo 3 (grátis) |
| `ANTHROPIC_API_KEY`, `KLING_API_KEY`, `ELEVENLABS_API_KEY` | *opcionais*, só se trocar para esses provedores pagos |

O guia completo, com links e passo a passo de cada conta, está no documento
"Fábrica de Novelinhas — passo a passo de configuração".

### 2) YouTube
1. console.cloud.google.com → crie um projeto → **APIs e serviços** → ative a **YouTube Data API v3**.
2. **Tela de consentimento OAuth**: tipo "Externo", adicione seu e-mail como usuário de teste
   e depois **publique o app** (em modo "teste" o token expira em 7 dias).
3. **Credenciais → Criar → ID do cliente OAuth → App para computador**.
4. No seu PC: `pip install requests` e `python scripts/autorizar_youtube.py`. Cole o Client ID e o
   Secret, autorize com a conta **dona do canal** e copie os 3 valores que aparecerem.
5. Envie o formulário de auditoria para liberar vídeos públicos.

### 3) TikTok
1. developers.tiktok.com → crie um app → adicione **Login Kit** e **Content Posting API**
   (ligue **Direct Post**), escopos `user.info.basic` e `video.publish`, cadastre uma Redirect URI.
2. No seu PC: `python scripts/autorizar_tiktok.py` e copie os 3 valores.
3. Enquanto não for auditado, deixe a conta do TikTok **privada** para o teste funcionar.

### 4) GitHub
1. Crie um repositório (ex.: `fabrica-novelinhas`) e envie todos estes arquivos.
   - Repositório **público**: minutos do Actions ilimitados (os secrets continuam secretos).
   - Repositório **privado**: também funciona; 1 episódio/dia cabe na cota mensal grátis de minutos.
2. **Settings → Secrets and variables → Actions → New repository secret**: cadastre cada chave.
3. **Settings → Actions → General → Workflow permissions**: marque *Read and write*.
4. Aba **Actions → "Gerar e publicar episódio" → Run workflow**, nesta ordem:
   1. `simulacao` — testa tudo sem gastar nada.
   2. `personagens` — cria as imagens de referência em `personagens/`. **Olhe e aprove**; se não
      gostar de alguma, apague o arquivo, ajuste a `aparencia` no `config.yaml` e rode de novo.
   3. `sem-publicar` — gera um episódio de verdade (~US$ 5). Baixe o vídeo em *Artifacts* e assista.
   4. `episodio` — gera e publica.
5. Pronto: a agenda passa a rodar sozinha. Para pausar, vá em Actions → o workflow → **Disable workflow**.

### Horário de publicação

**1 episódio por dia, publicado às 20:30 (Fortaleza)**, todos os dias. É a faixa de maior
consumo de vídeos curtos no Brasil (20h–0h). A execução começa às 19:25 e o vídeo pronto
espera até 20:30, porque o algoritmo julga o vídeo pelo desempenho nos primeiros 30–60 minutos.

Depois de 3–4 semanas, veja no YouTube Studio (*Quando seu público está no YouTube*) e no
TikTok Studio (*Seguidores → Atividade*) se o seu público tem outro pico e ajuste o `cron`
e o `ALVO` em `.github/workflows/episodio.yml`. Para voltar a postar mais vezes por dia,
basta acrescentar linhas de `cron` com o horário correspondente.

---

## Personalizar

- **`config.yaml`** — premissa, estilo visual, regras de conteúdo, personagens, nº e duração das
  cenas, resolução, modo de áudio, orçamento, privacidade e hashtags.
- **`musicas/`** — coloque MP3 **livres de direitos** (ex.: Biblioteca de Áudio do YouTube);
  o pipeline sorteia uma por episódio. Sem arquivos, o vídeo sai sem música.
- **`estado/serie.json`** — histórico da série (o roteirista lê para dar continuidade).
  Apagar os episódios dele faz a série "recomeçar".
- **Formatos de episódio** — lista `FORMATOS` em `pipeline/roteiro.py`.

## Rodar no seu computador

```bash
pip install -r requirements.txt          # e tenha o ffmpeg instalado
SIMULACAO=1 python -m pipeline.main      # teste sem chaves
python -m pipeline.main --sem-publicar   # com as chaves exportadas como variáveis de ambiente
```

O vídeo fica em `saida/epNNN/final.mp4`. No computador, se algo falhar no meio, rodar de novo
retoma o mesmo episódio sem pagar de novo as etapas já prontas. (No GitHub cada execução começa
do zero; uma falha no vídeo refaz o episódio inteiro na próxima rodada.)
