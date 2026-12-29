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


_MESES = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro")
_PEJORATIVO = re.compile(r"(?i)\b(?:baitol|boiol|viad|vead|bichon|bichinh|traveco|sapat[ãa]o)\w*")


def for_script(text: str) -> str:
    """Prepara a mensagem para a IA escrever e a voz falar: data vira data falada ("01/01" -> "1 de janeiro") e termo
    pejorativo para gay nem chega nela (pedir para não usar não bastou)."""
    def date(m: re.Match) -> str:
        d, mo = int(m[1]), int(m[2])
        return f"{'primeiro' if d == 1 else d} de {_MESES[mo - 1]}" if 1 <= d <= 31 and 1 <= mo <= 12 else m[0]
    text = re.sub(r"(?<![\w/.,-])(\d{2})/(\d{2})(?:/\d{2,4})?(?![\w/])", date, text)
    text = re.sub(r"(?<![\d:])00:00(?![\d:])", "meia-noite", text)
    return _PEJORATIVO.sub("[censurado]", text)


def gemini_keys(s) -> list[str]:
    """Chaves do Gemini na ordem de uso, sem repetir."""
    return list(dict.fromkeys(k for k in (s.gemini_api_key, getattr(s, "gemini_api_key_2", "")) if k))


_ANTES = {"dona", "seu", "sr", "sra", "dr", "dra", "prof", "professor", "professora", "tio", "tia", "vó", "vô", "pastor",
          "padre", "grupo", "loja", "equipe", "canal", "mc", "dj", "mr", "o", "a", "os", "as"}


def spoken_names(names, keep=()) -> dict[str, str]:
    """Nome inteiro -> como falar no podcast: só o primeiro nome ("Glemison - GD Tecnologia" -> "Glemison").
    Se duas pessoas ficariam iguais, vai junto o que diferencia. Os de `keep` (escritos no painel) saem como estão."""
    keep, names = set(keep), list(dict.fromkeys(names))

    def cut(name: str, n: int) -> str:
        w = [x for x in name.split() if any(c.isalnum() for c in x)]
        i = 0
        while i < len(w) - 1 and (w[i].lower().strip(".") in _ANTES or len(w[i].strip(".")) < 2):
            i += 1  # "Dona Lu", "Grupo Bnsc", "DJ Alok": a primeira palavra sozinha não é nome
        end = i + n
        while end < len(w) and w[end - 1].lower() in _PARTICULAS:
            end += 1  # não termina em "de", "da"
        return " ".join(w[:end]).strip(" -._") or name

    fixed = {n for n in names if n in keep or n.startswith(("número final", "Membro "))}
    out = {n: n if n in fixed else cut(n, 1) for n in names}
    for size in (2, 3, 99):
        count: dict[str, int] = {}
        for v in out.values():
            count[v.lower()] = count.get(v.lower(), 0) + 1
        same = [n for n in names if n not in fixed and count[out[n].lower()] > 1]
        if not same:
            break
        for n in same:
            out[n] = n if size == 99 else cut(n, size)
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
