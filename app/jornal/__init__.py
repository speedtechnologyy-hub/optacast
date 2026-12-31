"""Jornal do Dia: a página em imagem que acompanha o podcast. Usa SÓ o roteiro que foi gravado naquele episódio.

A IA leve escolhe as manchetes a partir do roteiro; o desenho é todo feito aqui, em vetor, sem custo."""
from __future__ import annotations

import io
import json
import logging
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from . import arte as a, palco

log = logging.getLogger("podcast.jornal")
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()

PROMPT = """Você é editor de capa de um jornal de humor de um grupo de WhatsApp. Abaixo está o roteiro do podcast de hoje. Faça a capa usando SOMENTE o que está nele: não acrescente fato, nome, número ou motivo que não esteja escrito.

- "principal": a história mais forte. Se teve guerra ou treta entre guilds, é ela. "titulo" de até 42 letras, como manchete de jornal popular: direta, com verbo, engraçada. "texto" de até 190 letras, com os detalhes e nomes.
- "historias": as 3 seguintes, uma por acontecimento, sem repetir a principal nem dividir a mesma história em duas. "titulo" de até 44 letras, "texto" de até 80 letras.
- "texto" traz um detalhe NOVO, que não está no título, em frase completa. Nunca repita o título com outras palavras, nem mude o sentido (morrer no jogo é "morreu no jogo", nunca só "morreu"). Sem outro detalhe no roteiro, deixe vazio.
- "frase": a melhor frase dita por alguém do grupo no roteiro, copiada igual, de até 80 letras, e "autor". Se não houver, deixe vazio.

CENA: cada história tem um desenho, e quem olha tem que entender o que aconteceu SEM ler o título. Você é o diretor de arte: escolha quem aparece, o que está fazendo e o detalhe que torna aquela história única. Mostre o momento mais engraçado, literalmente.
- "lugar": {lugares}.
- "pessoas": 1 ou 2. A primeira fica à esquerda, virada para a direita; a segunda, de frente para ela.
  - "nome": quem é, como está no roteiro. "quem": {quem}.
  - "pose": {poses}.
  - "roupa": vazio, "sunga" ou "fio_dental" (só se a história for sobre isso, e nunca para menor de idade).
  - "fala": até 40 letras, só se essa pessoa disse isso no roteiro. Copie as palavras dela, sem inventar. No máximo uma fala por cena. Na dúvida, deixe vazio.
- "objeto": {objetos}.
- "texto_objeto": só para celular ou placa: até 9 letras ou um número do roteiro (ex.: "449x").
- "carimbo": vazio, ou UMA palavra de até 10 letras que resume o fim da história (ex.: "EXPULSO", "FALIU"). No máximo em 2 cenas da página.
- "venceu": em guerra de guild, a cor ou o nome de quem ganhou.
Exemplo: "Fulano chutou Beltrano da guild" = lugar castelo; Fulano, guerreiro, chutando; Beltrano, pessoa, voando; carimbo EXPULSO.
Varie lugar e pose entre as cenas.

Regras: português do Brasil, com todos os acentos, sem emoji e sem ponto final nos títulos. Título é manchete com verbo e graça ("Blue apanha até da Red dormindo"), nunca etiqueta ("Cala a boca na call"). Só a primeira letra e os nomes em maiúscula. Palavrão pode, se estiver no roteiro. Não use orientação sexual, raça, região, religião ou doença como xingamento, nem nada sexual com menor de idade. Nada de telefone ou link. Chame as pessoas exatamente como no roteiro.
{about}
Responda SOMENTE com JSON: {{"principal":{{"titulo":"","texto":"","cena":{{"lugar":"","pessoas":[{{"nome":"","quem":"","pose":"","roupa":"","fala":""}}],"objeto":"","texto_objeto":"","carimbo":"","venceu":""}}}},"historias":[{{"titulo":"","texto":"","cena":{{}}}}],"frase":{{"texto":"","autor":""}}}}

ROTEIRO:
{script}
"""


def _clean(v, n: int) -> str:
    """Texto limpo e no tamanho: corta em palavra inteira, nunca no meio."""
    from ..script_writer import strip_emoji
    t = " ".join(strip_emoji(re.sub(r"<[^>]+>", "", str(v or ""))).split())
    if len(t) <= n:
        return t.rstrip(" .") if n < 60 else t
    if n >= 60:  # texto corrido: termina numa frase inteira; se não der, na última vírgula
        for end, least in ((r"[.!?](?=\s)", .3), (r"[,;](?=\s)", .4)):
            at = [m.start() for m in re.finditer(end, t[:n + 1])]
            if at and at[-1] > n * least:
                return t[:at[-1]] + ("" if n < 120 else ".")
        if n < 120:
            return ""  # frase única e comprida demais: melhor sem do que cortada
    return re.sub(r"\s+(?:e|a|o|de|da|do|em|que|com|por|pra|para|no|na|um|uma)$", "", t[:n + 1].rsplit(" ", 1)[0].rstrip(" ,;:.-"))


def _key(t: str) -> set[str]:
    return set(re.findall(r"[^\W_]{3,}", t.lower()))


def _plain(t: str) -> str:
    return re.sub(r"[\W_]+", " ", t.lower()).strip()


def _cena(c, script: str, i: int) -> dict:
    """Deixa a cena pronta para desenhar: opção que não existe vira uma neutra, e fala ou número fora do roteiro sai."""
    c = c if isinstance(c, dict) else {}
    pick = lambda v, ok, other: v if (v := str(v or "").strip().lower()) in ok else other
    plain, words, people, talked = " " + _plain(script) + " ", _key(script), [], False
    for x in [y for y in c.get("pessoas") or [] if isinstance(y, dict)][:2]:
        say = _clean(x.get("fala"), 46).strip("\"“”'‘’ ")
        k = _key(say)
        if talked or len(say) < 4 or not (f" {_plain(say)} " in plain or (len(k) >= 3 and len(k & words) >= len(k) * .9)):
            say = ""
        talked = talked or bool(say)
        people.append({"nome": _clean(x.get("nome"), 26), "quem": pick(x.get("quem"), palco.QUEM, "pessoa"), "pose": pick(x.get("pose"), palco.POSES, "parado"),
                       "roupa": pick(x.get("roupa"), palco.ROUPAS, ""), "fala": say})
    people = people or [{"nome": "", "quem": "pessoa", "pose": ("rindo", "desespero", "gritando", "mandando_a_real", "comemorando")[i % 5], "roupa": "", "fala": ""}]
    tag = lambda v, n: t if (t := " ".join(str(v or "").upper().split())) and len(t) <= n and all(q in script for q in re.findall(r"\d+", t)) else ""
    obj = pick(c.get("objeto"), palco.OBJETOS, "nenhum")
    label = tag(c.get("texto_objeto"), 10).replace("X", "x") if re.search(r"\d", str(c.get("texto_objeto"))) else tag(c.get("texto_objeto"), 10)
    return {"lugar": pick(c.get("lugar"), palco.LUGARES, ("castelo", "rua", "noite", "quarto", "bar")[i % 5]), "pessoas": people,
            "objeto": "nenhum" if obj == "placa" and not label else obj, "texto": label, "carimbo": tag(c.get("carimbo"), 11),
            "venceu": _clean(c.get("venceu"), 30).lower()}


def _acentos(v, script: str):
    """A IA às vezes come acento ("Joao", "anuncio"): se no roteiro a palavra só aparece acentuada, volta o acento."""
    bare = lambda w: "".join(c for c in unicodedata.normalize("NFD", w) if not unicodedata.combining(c))
    seen = {w.lower() for w in re.findall(r"[^\W\d_]{3,}", script)}
    full = {bare(w): w for w in seen if bare(w) != w and bare(w) not in seen}

    def word(m):
        w = m[0]
        ok = full.get(w.lower())
        return w if not ok else ok.upper() if w.isupper() else ok[0].upper() + ok[1:] if w[0].isupper() else ok

    if isinstance(v, str):
        return re.sub(r"[^\W\d_]{3,}", word, v)
    if isinstance(v, list):
        return [_acentos(x, script) for x in v]
    return {k: x if k in ("lugar", "quem", "pose", "roupa", "objeto") else _acentos(x, script) for k, x in v.items()} if isinstance(v, dict) else v


def editar(d: dict, script: str) -> dict | None:
    """Confere o que a IA devolveu contra o roteiro: nome, número ou frase que não está lá não entra."""
    d = _acentos(d, script)
    words, low = _key(script), script.lower()

    def true(text: str) -> bool:
        names = [w.lower() for w in re.findall(r"(?<=[\w,;] )[A-ZÀ-Ú][\wÀ-ú]{3,}", text)]
        grave = re.findall(r"morr\w+|morte\w*|faleceu|pres[oa]\b|internad\w+|agredi\w+|estupr\w+", text.lower())  # "mataram ele no jogo" não vira "morreu no hospital"
        return all(w in low for w in names) and all(w in low for w in grave)

    def story(x, nt: int, nx: int) -> dict | None:
        if not isinstance(x, dict):
            return None
        t, b = _clean(x.get("titulo"), nt), _clean(x.get("texto"), nx)
        if len(_key(b) - _key(t)) < 3:  # só repete o título
            b = ""
        if len(t) < 6 or not true(t):
            return None
        return {"titulo": t[0].upper() + t[1:], "texto": b if true(b) else "", "cena": x.get("cena")}

    top = story(d.get("principal"), 48, 210)
    rest = [y for y in (story(x, 50, 96) for x in d.get("historias") or []) if y][:4]
    if not top and rest:
        top = rest.pop(0)
    if not top:
        return None
    war = next((i for i, x in enumerate(rest) if isinstance(x["cena"], dict) and x["cena"].get("lugar") == "batalha"), None)
    if war is not None and not (isinstance(top["cena"], dict) and top["cena"].get("lugar") == "batalha"):  # guerra é sempre a capa
        top, rest[war] = rest[war], top
    stamps = 0
    for i, x in enumerate([top, *rest]):
        x["cena"] = _cena(x["cena"], script, i)
        stamps += bool(x["cena"]["carimbo"])
        if stamps > 2:
            x["cena"]["carimbo"] = ""
    f = d.get("frase") if isinstance(d.get("frase"), dict) else {}
    quote, who = _clean(f.get("texto"), 95).strip("\"“”'‘’ "), _clean(f.get("autor"), 40)
    k = _key(quote)
    if len(k) < 3 or len(k & words) < len(k) * .85 or who.split(" ")[0].lower() not in low:
        quote = ""
    return {"principal": top, "historias": rest, "frase": quote, "autor": who}


def escrever(turns: list[dict], s, about: str = "") -> dict | None:
    """Manchetes a partir do roteiro gravado (uma chamada da IA principal; a leve fica de reserva)."""
    from .. import script_writer as sw
    script = "\n".join(re.sub(r"<[^>]+>\s*", "", t["text"]) for t in turns)
    opts = lambda d: ", ".join(f'"{k}" ({v if isinstance(v, str) else v[-1]})' for k, v in d.items())
    prompt = PROMPT.format(script=script, lugares=opts(palco.LUGARES), quem=opts(palco.QUEM), poses=opts(palco.POSES), objetos=opts(palco.OBJETOS),
                           about=f"Quem é quem no grupo: {about}" if about else "")
    best, err = None, None
    # a IA leve às vezes erra uma vírgula ou aspas: conserta e, se a página veio pobre, pede de novo, para a IA leve
    for temp, light in ((0.8, False), (0.7, True), (0.4, True)):
        try:
            page = editar(_ler(sw._generate(s, prompt, json_mode=True, temperature=temp, timeout_s=60, light=light)), script)
        except Exception as e:  # noqa: BLE001
            err = err or e
            continue
        if page and (best is None or len(page["historias"]) > len(best["historias"])):
            best = page
        if best and len(best["historias"]) >= 3:
            break
    if best is None and err:
        raise err
    return best


def _ler(raw: str) -> dict:
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    try:
        d = json.loads(raw)
    except ValueError:
        from json_repair import repair_json
        d = repair_json(raw, return_objects=True)
    if isinstance(d, list):
        d = next((x for x in d if isinstance(x, dict) and x.get("principal")), {})
    return d if isinstance(d, dict) else {}


# ---------------------------------------------------------------- página
def _bal(t: str, font: str, size: float, w: float) -> list[str]:
    """Quebra equilibrada: evita uma palavra sozinha na última linha."""
    ls = a.wrap(t, font, size, w)
    if len(ls) < 2:
        return ls
    lo, hi = w * .45, w
    for _ in range(12):
        m = (lo + hi) / 2
        lo, hi = (lo, m) if len(a.wrap(t, font, size, m)) <= len(ls) and all(a.wid(x, font, size) <= w for x in a.wrap(t, font, size, m)) else (m, hi)
    return a.wrap(t, font, size, hi)


def _fit(t: str, font: str, size: int, w: float, lines: int, least: int) -> tuple[list[str], int]:
    while size > least and len(a.wrap(t, font, size, w)) > lines:
        size -= 1
    return _bal(t, font, size, w)[:lines], size


def _cores(art: str, st: dict, since: int) -> str:
    """Venceu o lado azul: troca as cores dos dois cavaleiros, também nos degradês criados desde `since`."""
    if re.search(r"blue|azul", st["cena"]["venceu"]):
        for x, y in (("#a3141d", "#2b56c4"), ("#5c0a12", "#132c74"), ("#27050a", "#070f30"), ("#8f121b", "#2145a8"), ("#b3161f", "#2f5fd8"), ("#7c0f17", "#1d3d94"),
                     ("#ff6a4d", "#8fb2ff"), ("#2f4a8f", "#8f2a30"), ("#182650", "#4a1015"), ("#0b1026", "#1c0508"), ("#23418f", "#8f161f"), ("#0a1233", "#2a0508"),
                     ("#5f8dff", "#ff7a5f"), ("#24408c", "#8c1a22"), ("#1c2f6e", "#6e141b"), ("#6f97ff", "#ff8a6f"), ("#141b33", "#2c0d11"), ("#4a6fd6", "#d65a4a"), ("#7fa2ff", "#ff9a7f")):
            art = art.replace(x, y)
            a.D[since:] = [t.replace(x, y) for t in a.D[since:]]
    return art


def _scene(i: int, x: float, y: float, w: float, h: float, st: dict) -> str:
    """Notícia deitada: o desenho de um lado e a manchete grande do outro, alternando."""
    aw = round(w * .5)
    tw, right = w - aw - 40, i % 2
    k = max(aw / 520, h / 262)
    art = f'<g transform="translate({(aw - 520 * k) / 2:.1f} 0) scale({k:.3f})">{palco.montar(st["cena"], foco=min(520, aw / k))}</g>'
    a.D.append(f'<clipPath id="q{i}"><rect width="{aw}" height="{h}"/></clipPath>')
    hl, hs = _fit(st["titulo"], "Anton", 46, tw, 4 if h < 330 else 5, 28)
    sl, ss = _fit(st["texto"], "Medium", 27, tw, 4 if len(hl) < 3 else 3, 22) if st["texto"] else ([], 0)
    while sl and len(hl) * hs * 1.14 + len(sl) * ss * 1.16 + 14 > h - 24:  # não coube: a manchete manda
        sl = [] if len(a.wrap(st["texto"], "Medium", ss, tw)) > len(sl) - 1 else sl[:-1]
    if sl and len(a.wrap(st["texto"], "Medium", ss, tw)) > len(sl):
        sl = []
    ax, tx = (w - aw, 20) if right else (0, aw + 22)
    o = f'<g transform="translate({x} {y})">{a.R(0, 0, w, h, "#15101a")}<g transform="translate({ax} 0)"><g clip-path="url(#q{i})">{art}</g></g>'
    yy = (h - len(hl) * hs * 1.14 - (len(sl) * ss * 1.16 + 12 if sl else 0)) / 2 + hs * .96
    for t in hl:
        o += a.T(tx, yy, t, hs)
        yy += hs * 1.14
    yy += ss - hs * .96 + 10
    for t in sl:
        o += a.T(tx, yy, t, ss, "Medium", "#d9cebd")
        yy += ss * 1.16
    return o + "</g>"


def _hero(st: dict, w: int, h: int) -> str:
    c = st["cena"]
    a.D.append(f'<clipPath id="capa"><rect width="{w}" height="{h}"/></clipPath>')
    if c["lugar"] == "batalha" and c["venceu"]:  # guerra com vencedor: a grande cena dos dois cavaleiros
        n = len(a.D)
        art = f'<g transform="translate({(w - 1080 * .73) / 2:.0f} {h - 740}) scale(.73)">{_cores(a.hero(), st, n)}</g>'
    else:
        k = max(w / 520, 1.9)
        art = f'<g transform="translate({(w - 520 * k) / 2:.0f} {h - 300 * k - 20:.0f}) scale({k:.3f})">{palco.montar(c, foco=w / k)}</g>'
    return (f'<g clip-path="url(#capa)">{art}</g>' + a.R(0, 0, w, 300, a.lin([(0, a.K, .96), (.62, a.K, .7), (1, a.K, 0)]))
            + a.R(0, h - 230, w, 230, a.lin([(0, a.K, 0), (.42, a.K, .88), (1, a.K, 1)])))


def nome(grupo: str) -> str:
    """"Tretas do WOD" vira "Jornal do WOD"; nome sem "do/da" vira "Jornal Nome"."""
    m = re.search(r"(?i).*\b(d[oae]s?\s+\S.*)$", grupo.strip())
    return "Jornal " + (m[1] if m else grupo.strip())


LARGURA, ALTURA = 1600, 900  # página deitada, 16 por 9


def desenhar(d: dict, titulo: str, quando: datetime) -> str:
    """Página deitada: a notícia principal à esquerda, até três à direita e a frase do dia embaixo."""
    a.D[:] = [a.BLUR]
    W, H, K, B, G = LARGURA, ALTURA, a.K, a.BONE, a.GOLD
    top, st = d["principal"], d["historias"][:3]
    w, h = (980 if st else W), (H - 112 if d["frase"] else H)
    o = _hero(top, w, h)
    m = w - 80
    name, size = nome(titulo).upper(), 50
    while size < 170 and a.wid(name, "Anton", size + 1) < m:
        size += 1
    o += a.T(w / 2, 26 + size * .98, name, size, "Anton", B, "middle")
    y = 26 + size * .98 + 52
    o += a.T(42, y, "DAS 24 HORAS", 42, "Anton", G) + a.T(w - 42, y - 2, f"{quando.day} de {MESES[quando.month - 1]} de {quando.year}", 30, "SemiBold", "#fff", "end")
    hl, hs = _fit(top["titulo"], "Anton", 66, m, 1, 48)
    if len(a.wrap(top["titulo"], "Anton", hs, m)) > 1:
        hl, hs = _fit(top["titulo"], "Anton", 54, m, 2, 38)
    sl, ss = _fit(top["texto"], "Medium", 31, m, 2, 25) if top["texto"] else ([], 0)
    y = h - 18 - len(sl) * ss * 1.18 - (len(hl) - 1) * hs * 1.1
    for t in hl:
        o += a.T(40, y, t, hs)
        y += hs * 1.1
    y += ss - hs * 1.1 + 14
    for t in sl:
        o += a.T(40, y, t, ss, "Medium", "#e6dccc")
        y += ss * 1.18
    for i, x in enumerate(st):
        ph = (h - 8 * (len(st) - 1)) / len(st)
        o += _scene(i, w + 8, i * (ph + 8), W - w - 8, ph, x)
    if d["frase"]:
        qy, who = h + 8, d["autor"]
        ql, qs = _fit(f"“{d['frase']}”", "Anton", 50, W - 120 - a.wid(who, "SemiBold", 34), 2, 32)
        o += a.R(0, qy, W, H - qy, a.lin([(0, "#a3131b", 1), (1, "#5a080d", 1)], 1, 1)) + a.tex_box(0, qy, W, H - qy)
        yy = qy + (H - qy - len(ql) * qs * 1.14) / 2 + qs * .95
        for t in ql:
            o += a.T(40, yy, t, qs, "Anton", "#fff3df")
            yy += qs * 1.14
        o += a.T(W - 40, (qy + H) / 2 + 12, who, 34, "SemiBold", G, "end")
    a.D.append('<filter id="gr" x="0" y="0" width="1" height="1"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="4"/><feColorMatrix values="0 0 0 0 1  0 0 0 0 .92  0 0 0 0 .8  0 0 0 1.4 -.72"/></filter>')
    return f'<defs>{"".join(a.D)}</defs>{a.R(0, 0, W, H, K)}{o}<rect width="{W}" height="{H}" filter="url(#gr)" opacity=".17"/>'


_lock = __import__("threading").Lock()  # o desenho usa listas compartilhadas: uma página por vez


def criar(d: dict, titulo: str, quando: datetime, out: Path, largura: int = 2400) -> Path:
    import resvg_py
    from PIL import Image
    with _lock:
        body = desenhar(d, titulo, quando)
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="{ALTURA * largura // LARGURA}" viewBox="0 0 {LARGURA} {ALTURA}">{body}</svg>'
    png = bytes(resvg_py.svg_to_bytes(svg_string=svg, font_files=[str(p) for p in a.FONTES.glob("*.ttf")], skip_system_fonts=True))
    Image.open(io.BytesIO(png)).convert("RGB").save(out, "JPEG", quality=90, subsampling=0, optimize=True)
    return out
