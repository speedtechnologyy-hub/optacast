"""Pequenas limpezas de texto usadas pelo recebimento de mensagens e pelo roteiro."""
import re

_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF\uFE0F\u200D\u20E3\U000E0000-\U000E007F]+"
)


def strip_emoji(text: str) -> str:
    """Tira emojis e símbolos (a voz ficaria lendo "machado", "faca"...) e arruma os espaços."""
    return re.sub(r"\s{2,}", " ", _EMOJI.sub(" ", text or "")).strip()


_UNIDADES = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze",
             "doze", "treze", "catorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
_DEZENAS = ["", "", "vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
_CENTENAS = ["", "cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos",
             "oitocentos", "novecentos"]


def extenso(n: int) -> str:
    """Número por extenso em português (0 a 9999), para conferir o que a voz vai ler."""
    if n < 20:
        return _UNIDADES[n]
    if n < 100:
        d, u = divmod(n, 10)
        return _DEZENAS[d] + (f" e {_UNIDADES[u]}" if u else "")
    if n == 100:
        return "cem"
    if n < 1000:
        c, r = divmod(n, 100)
        return _CENTENAS[c] + (f" e {extenso(r)}" if r else "")
    m, r = divmod(n, 1000)
    head = "mil" if m == 1 else f"{extenso(m)} mil"
    return head + (f" e {extenso(r)}" if r and (r < 100 or r % 100 == 0) else (f" {extenso(r)}" if r else ""))


_PHONE = re.compile(r"[\d\s().+\-\u200e\u202a-\u202f]+")


def phone_digits(name: str) -> str:
    """"+55 93 8420-3648" -> "559384203648". Vazio se não for número (telefone ou identificador do WhatsApp)."""
    d = re.sub(r"\D", "", name or "")
    return d if len(d) >= 8 and _PHONE.fullmatch(name) else ""


def phone_variants(d: str) -> list[str]:
    """Celular do Brasil pode vir com ou sem o 9 da frente: devolve as duas formas."""
    out = [d]
    if d.startswith("55") and len(d) == 13 and d[4] == "9":
        out.append(d[:4] + d[5:])
    elif d.startswith("55") and len(d) == 12:
        out.append(d[:4] + "9" + d[4:])
    return out


_PARTICULAS = {"de", "da", "do", "das", "dos", "e", "di", "du", "van", "von"}


def clean_sender(name: str) -> str:
    """Apelido do WhatsApp sem emoji e sem sobras como "Felipe -" ou "~Ana"."""
    n = strip_emoji(name)
    n = re.sub(r"[^\w\s'’.-]", " ", n)
    n = re.sub(r"\s+", " ", n).strip(" -._~")
    if not any(ch.isalnum() for ch in n):  # só símbolos ("~~"): não é nome
        return ""
    # sobrenome digitado em minúscula ("Vinicius zawierucha") vira "Zawierucha"
    return " ".join(w if (not w.islower() or w in _PARTICULAS) else w[:1].upper() + w[1:] for w in n.split(" "))
