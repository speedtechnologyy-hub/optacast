"""Pede ao Gemini um roteiro de conversa entre dois apresentadores."""
import json
import logging
import re
from dataclasses import dataclass

from google import genai
from google.genai import types

from .config import Settings

log = logging.getLogger("script")


@dataclass
class Turn:
    speaker: str  # nome do apresentador
    style: str
    text: str


PROMPT = """Você escreve o roteiro de um podcast diário em português do Brasil que resume as últimas 24 horas de um grupo de WhatsApp chamado "{group}".

Apresentadores (exatamente estes nomes): {a} e {b}. Eles são parceiros de estúdio, animados e descontraídos, como numa conversa de verdade.

ESTRUTURA OBRIGATÓRIA do episódio (siga esta ordem):
1. ABERTURA ({a}): "{greeting}, galera do {group}!" e boas-vindas a mais um episódio do podcast "{podcast}", que traz o resumo das últimas 24 horas.
2. PLACAR: diga o total de mensagens do dia e quem foi o "{top_title}" (quem mais falou) com a quantidade de mensagens, seguido dos próximos do ranking com as quantidades. Use SOMENTE os números dos DADOS abaixo. {b} reage com uma frase curta e simpática ("É isso aí!", "Grupo movimentado hoje!") e {a} puxa: "Vamos direto para os destaques".
3. DESTAQUES: 3 a 5 assuntos mais importantes ou mais comentados. Para cada um diga QUEM levantou, QUEM respondeu ou propôs solução, com detalhes concretos (ferramentas, números, nomes citados). Os apresentadores se alternam e o outro comenta curtinho ("Exatamente.", "Boa!", "Essa é importante.") ou complementa. Sinalize a troca de assunto ("Outro ponto quente foi...", "E falando em eventos...").
4. RESTANTE DOS ACONTECIMENTOS ("Passando para o restante dos acontecimentos..."): rajada rápida de assuntos menores, uma frase cada, sempre citando o nome da pessoa (dúvidas, pedidos de ajuda, links, avisos).
5. FECHAMENTO: "É isso aí, galera." resumo de uma linha do clima do dia, agradeça a quem participou, avise que amanhã tem mais um episódio do "{podcast}" e termine EXATAMENTE com: "{sign_off}"

Regras:
- Conte só o que realmente rolou, com base na transcrição e nos dados. Não invente fatos, nomes ou números.
- Fale das pessoas pelo primeiro nome que aparece na transcrição.
- Comentários e reações dos apresentadores devem ser sobre o que as pessoas disseram, com leve humor e provocações carinhosas quando couber, sem ofender ninguém.
- Soe humano: frases curtas, concordâncias, reações. Nada de ler lista seca nem tom de locutor de rádio.
- Pode usar, com moderação, as marcações <laugh>, <short pause> e <sigh> dentro do texto.
- Não leia links, telefones, senhas ou dados pessoais sensíveis. Se algo for muito privado, pule.
- Tamanho: cerca de {words} palavras no total.
- "style" é uma direção curta de como falar (ex.: "animado", "curioso", "mais calmo", "rindo").

DADOS do dia (use exatamente):
{facts}

Responda SOMENTE com JSON neste formato:
{{"turns":[{{"speaker":"{a}","style":"animado","text":"..."}},{{"speaker":"{b}","style":"curioso","text":"..."}}]}}

Transcrição do dia (hora, quem falou: mensagem):
{transcript}
"""


def greeting_for(hour: int) -> str:
    return "Bom dia" if hour < 12 else "Boa tarde" if hour < 18 else "Boa noite"


def build_facts(stats: dict, top_title: str) -> str:
    lines = [f"- Total de mensagens: {stats['total']}"]
    for i, (who, n) in enumerate(stats["ranking"]):
        label = f"{top_title} (quem mais falou)" if i == 0 else f"{i + 1}º lugar"
        lines.append(f"- {label}: {who} com {n} {'mensagem' if n == 1 else 'mensagens'}")
    return "\n".join(lines)


def _parse(raw: str, s: Settings) -> list[Turn]:
    raw = raw.strip()
    raw = re.sub(r"^```(?:json)?|```$", "", raw, flags=re.M).strip()
    data = json.loads(raw)
    turns_raw = data["turns"] if isinstance(data, dict) else data
    names = {s.host_a.lower(): s.host_a, s.host_b.lower(): s.host_b}
    turns: list[Turn] = []
    for i, t in enumerate(turns_raw):
        text = str(t.get("text", "")).strip()
        if not text:
            continue
        speaker = names.get(str(t.get("speaker", "")).strip().lower())
        if speaker is None:  # nome estranho: alterna
            speaker = s.host_a if i % 2 == 0 else s.host_b
        turns.append(Turn(speaker, str(t.get("style", "")).strip(), text))
    if len(turns) < 2:
        raise ValueError("roteiro curto demais")
    return turns


def write_script(
    transcript: str, s: Settings, group_name: str = "", stats: dict | None = None, hour: int = 19
) -> list[Turn]:
    words = int(min(750, max(300, len(transcript) / 4)))
    stats = stats or {"total": 0, "ranking": []}
    prompt = PROMPT.format(
        a=s.host_a, b=s.host_b, podcast=s.podcast_name, words=words, transcript=transcript,
        group=group_name or "grupo", greeting=greeting_for(hour), top_title=s.top_title,
        sign_off=s.sign_off, facts=build_facts(stats, s.top_title),
    )
    client = genai.Client(api_key=s.gemini_api_key)
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            resp = client.models.generate_content(
                model=s.text_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json", temperature=1.0
                ),
            )
            return _parse(resp.text or "", s)
        except Exception as e:  # noqa: BLE001
            last_err = e
            log.warning("roteiro: tentativa %d falhou: %s", attempt + 1, e)
    raise RuntimeError(f"não consegui gerar o roteiro: {last_err}")
