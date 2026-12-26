"""Importa a conversa exportada do WhatsApp (.zip ou .txt) para o OptaCast.

Serve para recuperar um dia em que o aviso (webhook) falhou. Mensagens repetidas
são ignoradas, então importar duas vezes não duplica nada."""
import hashlib
import io
import re
import zipfile
from collections import Counter
from datetime import datetime
from zoneinfo import ZoneInfo

from .textutil import phone_digits

# iPhone: [13/12/2026 21:26:05] Nome: texto   |   Android: 13/12/2026 21:26 - Nome: texto
_IOS = re.compile(r"^‎?\[(\d{1,2})/(\d{1,2})/(\d{2,4})[,\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp]\.?[Mm]\.?)?\]\s(.*)$")
_AND = re.compile(r"^‎?(\d{1,2})/(\d{1,2})/(\d{2,4})[,\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp]\.?[Mm]\.?)?\s-\s(.*)$")

_SKIP = ("mídia oculta", "imagem ocultada", "vídeo ocultado", "áudio ocultado", "figurinha omitida",
         "sticker omitted", "image omitted", "video omitted", "audio omitted", "gif omitido",
         "documento omitido", "mensagem apagada", "você apagou esta mensagem", "esta mensagem foi apagada",
         "aguardando mensagem", "<mídia oculta>", "contato omitido", "localização:")


def read_text(data: bytes) -> str:
    """Pega o texto do .txt, ou o primeiro .txt de dentro do .zip."""
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if n.lower().endswith(".txt") and not n.startswith("__MACOSX")]
            if not names:
                raise ValueError("Não achei o arquivo .txt dentro do zip.")
            data = z.read(sorted(names, key=lambda n: -z.getinfo(n).file_size)[0])
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Não consegui ler o texto do arquivo.")


def _to_ts(d, mo, y, h, mi, s, ampm, tz: ZoneInfo, day_first: bool) -> int | None:
    d, mo, y, h, mi = int(d), int(mo), int(y), int(h), int(mi)
    if not day_first:
        d, mo = mo, d
    if y < 100:
        y += 2000
    if ampm:
        pm = ampm.lower().startswith("p")
        h = h % 12 + (12 if pm else 0)
    try:
        return int(datetime(y, mo, d, h, mi, int(s or 0), tzinfo=tz).timestamp())
    except ValueError:
        return None


def parse(text: str, tz_name: str) -> list[tuple[int, str, str]]:
    """Devolve [(ts, remetente, texto)]."""
    tz = ZoneInfo(tz_name)
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    heads = []
    for ln in lines:
        m = _IOS.match(ln) or _AND.match(ln)
        heads.append(m)
    # se algum primeiro número passa de 12 é dia/mês; se o segundo passa, é mês/dia; senão assume dia/mês (Brasil)
    day_first = True
    for m in heads:
        if m and int(m.group(2)) > 12:
            day_first = False
            break
    out: list[list] = []
    for ln, m in zip(lines, heads):
        if m:
            ts = _to_ts(*m.groups()[:7], tz, day_first)
            rest = m.group(8)
            if ts is None:
                continue
            if ": " not in rest:  # aviso do sistema (entrou, saiu, mudou o nome do grupo)
                out.append([ts, "", None])
                continue
            who, body = rest.split(": ", 1)
            out.append([ts, who.strip().lstrip("\u200e\u202f\u00a0~ ").strip() or "Membro", body])
        elif out and out[-1][2] is not None:
            out[-1][2] += "\n" + ln  # continuação de mensagem com várias linhas
    res = []
    for ts, who, body in out:
        if body is None or not who:
            continue
        body = body.strip().lstrip("‎").strip()
        low = body.lower()
        if not body or any(low.startswith(s) or low == s for s in _SKIP):
            continue
        res.append((ts, who, body))
    return res


def match_live(live, rows) -> tuple[set[int], dict[str, str]]:
    """Compara as linhas do arquivo com o que chegou ao vivo no MESMO grupo. Devolve quais são repetidas (mesmo texto,
    até 60 s de diferença) e quem é quem: o arquivo traz telefone ou nome da agenda, ao vivo vem o nome do perfil."""
    def norm(t: str) -> str:
        return " ".join(re.sub(r"[\u200e\u202a-\u202f]", "", t).split()).lower()

    by_text: dict[str, list] = {}
    for who, body, ts in live:
        by_text.setdefault(norm(body), []).append((ts, who))
    dup: set[int] = set()
    votes: dict[str, Counter] = {}
    for i, (ts, who, body) in enumerate(rows):
        near = by_text.get(norm(body), [])
        hit = min((x for x in near if abs(x[0] - ts) <= 60), key=lambda x: abs(x[0] - ts), default=None)
        if hit is None:
            continue
        near.remove(hit)
        dup.add(i)
        if len(norm(body)) >= 8 and hit[1] not in ("Eu", "Você") and not phone_digits(hit[1]):
            votes.setdefault(who, Counter())[hit[1]] += 1
    alias = {}
    for who, c in votes.items():
        name, n = c.most_common(1)[0]
        if n >= 2 and n >= 0.8 * sum(c.values()) and name != who:  # só com certeza: 2+ mensagens iguais e sem dúvida
            alias[who] = name
    return dup, alias


def import_into(db, jid: str, data: bytes, tz_name: str, days: float = 2.0, now: int | None = None, since: int | None = None) -> dict:
    import time as _t
    now = now or int(_t.time())
    rows = parse(read_text(data), tz_name)
    total = len(rows)
    since = since if since is not None else now - int(days * 86400)
    rows = [r for r in rows if since <= r[0] <= now + 3600]
    dup, alias = match_live(db.live_messages(jid, since - 60), rows)
    added = 0
    for i, (ts, who, body) in enumerate(rows):
        if i in dup:
            continue
        name = alias.get(who) or phone_digits(who) or who
        mid = "imp-" + hashlib.sha1(f"{jid}|{ts}|{who}|{body}".encode()).hexdigest()[:24]
        before = db.count_message(mid)
        db.add_message(mid, jid, name, body, ts)
        if not before:
            added += 1
    return {"lidas": total, "importadas": added}
