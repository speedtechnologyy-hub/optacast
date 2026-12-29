"""Garimpo do dia para o modo zoeira: acha, no código, os momentos em que a galera riu ou a treta esquentou.
Não depende de IA: lê o dia inteiro e devolve pedaços da conversa original, com as falas como foram escritas."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

_LINE = re.compile(r"^\[(\d\d):(\d\d)\] ([^:]{1,60}): ?(.*)$")
_LAUGH = re.compile(r"(?i)k{3,}|(?:ks|sk){2,}|(?:ha|he|hua|rs|ah){3,}|\brs{2,}\b|😂|🤣|😹|💀")
_SPICE = re.compile(
    r"(?i)\b(?:porra|caralh\w*|krl|crl|put[ao]\w*|fod\w+|fds|vsf|vtnc|tnc|tmnc|cu|cuz\w+|merda|bosta|arromba\w*|corno\w*|chifr\w+|"
    r"pau|pinto|rola|piroca|buceta|xota|bunda|transa\w*|punheta|gozo\w*|peid\w+|cag\w+|mij\w+|pelad\w+|virgem|gay|lgbt\w*|"
    r"burro\w*|otári\w+|otario\w*|lixo|palhaç\w+|chor\w+|vergonha|bêbad\w+|bebad\w+|cacha\w+|maconha|"
    r"mulher|esposa|patroa|sogra|namorad\w+|ex)\b")
_NOISE = re.compile(r"(?i)https?://|^\s*(?:\[?(?:figurinha|sticker|imagem|vídeo|video|áudio|audio|gif|documento)[^\]]*\]?)?\s*$|podcast|optacast")


@dataclass
class Moment:
    start: int
    end: int
    score: float
    when: str
    who: list[str] = field(default_factory=list)
    text: str = ""


def _parse(transcript: str) -> list[tuple[int, str, str]]:
    """(minuto corrido, quem, texto). Linha sem cabeçalho continua a mensagem anterior; a virada do dia soma 24 h."""
    transcript = re.sub(r"[\u200e\u200f\u2066-\u2069]|<Mensagem editada>|(?:imagem|figurinha|vídeo|áudio|GIF) ocultad[ao]", "", transcript)
    transcript = re.sub(r"@\s?~\s?", "@", transcript)
    out: list[tuple[int, str, str]] = []
    day, last = 0, -1
    for ln in transcript.splitlines():
        m = _LINE.match(ln)
        if not m:
            if out and ln.strip():
                t, w, x = out[-1]
                out[-1] = (t, w, (x + " " + ln.strip())[:600])
            continue
        mins = int(m[1]) * 60 + int(m[2])
        if mins < last - 60:
            day += 1440
        last = mins
        out.append((day + mins, m[3].strip(), m[4].strip()[:600]))
    return out


def _bare(text: str) -> str:
    return re.sub(r"[\W_]+", "", _LAUGH.sub("", text))


def find(transcript: str, limit: int = 16, before: int = 7, after: int = 9) -> list[Moment]:
    """Os melhores momentos do dia, em ordem de graça. Cada risada conta para o que veio logo antes dela."""
    rows = _parse(transcript)
    n = len(rows)
    heat = [0.0] * n
    laughed: dict[str, int] = {}
    for i, (t, who, text) in enumerate(rows):
        if _LAUGH.search(text):
            only = not _bare(text)  # "kkkkk" sozinho é reação; "kkk" no meio da própria frase vale menos
            power = (1.0 if only else 0.45) * min(2.0, 1 + max((len(x) for x in re.findall(r"(?i)k{3,}", text)), default=0) / 25)
            if t - laughed.get(who, -99) <= 3:  # a mesma pessoa rindo sem parar conta pouco: vale é a turma rindo
                power *= 0.35
            laughed[who] = t
            seen = 0
            for j in range(i - 1, max(-1, i - 9), -1):  # quem fez rir foi outra pessoa, pouco antes
                if t - rows[j][0] > 6 or seen >= 3:
                    break
                if rows[j][1] == who or not _bare(rows[j][2]) or _NOISE.search(rows[j][2]):
                    continue
                heat[j] += power * (1.0, 0.5, 0.25)[seen]
                seen += 1
        if not _NOISE.search(text):
            heat[i] += min(1.2, 0.5 * len(_SPICE.findall(text)))
            letters = re.sub(r"[^A-Za-zÀ-ú]", "", text)
            if len(letters) > 12 and letters.isupper():  # berro
                heat[i] += 0.5
    out: list[Moment] = []
    # janela de 8 mensagens: risada de várias pessoas no mesmo pedaço vale mais do que um "kkk" solto
    base = [sum(heat[i:i + 8]) for i in range(n)]
    taken = [False] * n
    for i in sorted(range(n), key=lambda k: -base[k]):
        if len(out) >= limit or base[i] < 1.0:
            break
        peak = max(range(i, min(n, i + 8)), key=lambda k: heat[k])
        a, b = peak, peak
        while a > 0 and peak - a < before and rows[a][0] - rows[a - 1][0] <= 12:
            a -= 1
        while b < n - 1 and b - peak < after and rows[b + 1][0] - rows[b][0] <= 12:
            b += 1
        if any(taken[a:b + 1]):
            if sum(taken[a:b + 1]) > (b - a + 1) * 0.35 or taken[peak]:
                continue
        for k in range(a, b + 1):
            taken[k] = True
        if peak == i and not heat[peak]:
            continue
        laughers = len({r[1] for r in rows[a:b + 1] if _LAUGH.search(r[2])})
        out.append(_cut(rows, a, b, base[i] + 0.9 * laughers))
    return sorted(out, key=lambda m: -m.score)


def _cut(rows, a: int, b: int, score: float) -> Moment:
    body = [r for r in rows[a:b + 1] if _bare(r[2]) or _LAUGH.search(r[2])]
    lines: list[str] = []
    for _t, w, x in body:  # três "kkkk" seguidos da mesma pessoa viram um
        ln = f"{w}: {x}"
        if lines and not _bare(x) and lines[-1].startswith(f"{w}: ") and not _bare(lines[-1][len(w) + 2:]):
            continue
        lines.append(ln)
    return Moment(a, b, round(score, 2), f"{rows[a][0] // 60 % 24:02d}:{rows[a][0] % 60:02d}",
                  [w for w, _ in Counter(r[1] for r in body).most_common(6)], "\n".join(lines)[:1600])


def locate(transcript: str, picks: list[dict], before: int = 6, after: int = 7) -> list[Moment]:
    """Falas que a IA garimpou -> pedaço da conversa ORIGINAL em volta. Fala que não existe na conversa é descartada."""
    rows = _parse(transcript)
    norm = [_bare(r[2]).lower() for r in rows]
    out = []
    for p in picks:
        key = _bare(str(p.get("fala") or "")).lower()
        if len(key) < 6:
            continue
        i = next((k for k, x in enumerate(norm) if x and (key in x or (len(x) >= 12 and x in key))), None)
        if i is None:
            continue
        a, b = i, i
        while a > 0 and i - a < before and rows[a][0] - rows[a - 1][0] <= 12:
            a -= 1
        while b < len(rows) - 1 and b - i < after and rows[b + 1][0] - rows[b][0] <= 12:
            b += 1
        try:
            note = max(0.0, min(10.0, float(p.get("nota") or 0)))
        except (TypeError, ValueError):
            note = 5.0
        out.append(_cut(rows, a, b, note))
    return out


def merge(laughs: list[Moment], picks: list[Moment], limit: int = 18) -> list[Moment]:
    """Junta o que a galera riu com o que a IA achou absurdo. Quem aparece nas duas listas sobe."""
    top = max((m.score for m in laughs), default=1) or 1
    out = [Moment(m.start, m.end, round(m.score / top * 9, 2), m.when, m.who, m.text) for m in laughs]
    for p in sorted(picks, key=lambda m: -m.score):
        same = next((m for m in out if min(m.end, p.end) - max(m.start, p.start) >= 3), None)
        if same:
            same.score = round(max(same.score, p.score) + 2, 2)
        else:
            out.append(p)
    return sorted(out, key=lambda m: -m.score)[:limit]


def material(moments: list[Moment]) -> str:
    return "\n\n".join(f"### MOMENTO {i} ({m.when})\n{m.text}" for i, m in enumerate(moments, 1))


def fake_quotes(texts: list[str], source: str) -> list[int]:
    """Falas do roteiro com citação entre aspas que ninguém escreveu (compara com a conversa original)."""
    src = re.sub(r"[\W_]+", " ", source).lower()
    words = set(src.split())
    bad = []
    for i, t in enumerate(texts):
        for q in re.findall(r"[\"“‘']([^\"”’']{12,})[\"”’']", t):
            w = re.sub(r"[\W_]+", " ", q).lower().split()
            if len(w) >= 3 and sum(x in words for x in w) < len(w) * 0.7:
                bad.append(i)
                break
    return bad
