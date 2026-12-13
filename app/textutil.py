"""Pequenas limpezas de texto usadas pelo recebimento de mensagens e pelo roteiro."""
import re

_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF\uFE0F\u200D\u20E3\U000E0000-\U000E007F]+"
)


def strip_emoji(text: str) -> str:
    """Tira emojis e símbolos (a voz ficaria lendo "machado", "faca"...) e arruma os espaços."""
    return re.sub(r"\s{2,}", " ", _EMOJI.sub(" ", text or "")).strip()


def clean_sender(name: str) -> str:
    """Apelido do WhatsApp sem emoji e sem sobras como "Felipe -" ou "~Ana"."""
    n = strip_emoji(name)
    n = re.sub(r"[^\w\s'’.-]", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" -._~")
    return n
