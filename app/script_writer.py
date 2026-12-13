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


PROMPT = """Você escreve o roteiro de um podcast diário em português do Brasil que resume as conversas de um grupo de WhatsApp.

Apresentadores (exatamente estes nomes): {a} e {b}. Eles são amigos, falam de forma natural e descontraída, como numa conversa de verdade.

Regras:
- Conte o que realmente rolou no grupo, só com base na transcrição. Não invente fatos, nomes ou números.
- Fale das pessoas pelo primeiro nome que aparece na transcrição.
- Comece com uma abertura curta e animada citando o nome do podcast ("{podcast}"), e termine com um fechamento rápido.
- Agrupe por assunto, destaque as melhores discussões, piadas e decisões. Ignore papo irrelevante e mensagens repetidas.
- Soe humano: frases curtas, interrupções, reações ("sério?", "pera aí"), concordâncias e pequenas provocações. Nada de leitura de lista nem tom de locutor.
- Pode usar, com moderação e no ponto certo, as marcações <laugh>, <short pause> e <sigh> dentro do texto.
- Não leia links, telefones, senhas ou dados pessoais sensíveis. Se algo for muito privado, pule.
- Tamanho: cerca de {words} palavras no total.
- "style" é uma direção curta de como falar aquele trecho (ex.: "animado", "rindo", "mais calmo", "curioso").

Responda SOMENTE com JSON neste formato:
{{"turns":[{{"speaker":"{a}","style":"animado","text":"..."}},{{"speaker":"{b}","style":"curioso","text":"..."}}]}}

Transcrição do dia (hora, quem falou: mensagem):
{transcript}
"""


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


def write_script(transcript: str, s: Settings) -> list[Turn]:
    words = int(min(750, max(300, len(transcript) / 4)))
    prompt = PROMPT.format(
        a=s.host_a, b=s.host_b, podcast=s.podcast_name, words=words, transcript=transcript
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
