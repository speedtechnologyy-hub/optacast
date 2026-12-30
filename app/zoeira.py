"""Modo zoeira: a receita do episódio que o grupo aprovou (28/12, 18:00), cobrindo o dia inteiro.

1. notas: a IA leve lê todas as partes do dia (guerra, novidade, treta, zoeira) e o código acha onde a galera riu.
2. roteiro e retoque de humor: os mesmos dois passos e os mesmos textos daquele episódio, com a IA principal.
3. revisão: devolve apenas as falas com problema. O resto fica como foi escrito."""
from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import momentos

log = logging.getLogger("podcast.zoeira")
LIMIT = 445  # palavras: na voz natural dá perto de 3 minutos (485 deram 3min15)
WAITS = (65,)  # segundos antes de tentar a IA principal de novo (o limite por minuto passa sozinho)
SHORT = 14_000  # dia pequeno: a IA lê a conversa inteira, sem notas
_notes: dict[int, str] = {}

TONE = ("Tom: COMÉDIA de resenha entre amigos, bem engraçado de verdade (não só animado). Para CADA destaque: "
        "conte o fato real em uma frase e DEPOIS faça a piada. Técnicas: comparação absurda e exagerada "
        "(\"foi tanta treta que parecia novela das nove\"), apelido carinhoso e provocação ao personagem da "
        "história, falsa seriedade (narrar a treta como jornal esportivo ou como se fosse tragédia), "
        "gritar o óbvio com ironia, resposta rápida do outro apresentador que desmonta ou piora a piada, "
        "e voltar a uma piada anterior (callback). Os dois se interrompem, riem, discordam e se zoam. "
        "Frases curtas, ritmo de stand-up. A graça vem do que REALMENTE foi dito; os apresentadores "
        "podem exagerar na opinião e na comparação, mas NUNCA afirmar fatos novos sobre o que as pessoas "
        "disseram ou fizeram.\n"
        "REGRAS PARA DAR RISADA DE VERDADE:\n"
        "- NÃO leia lista nem recite quem disse o quê. Os dois CONVERSAM: um conta, o outro reage (espanto, "
        "ironia, grito, 'peraí', 'não acredito'), e a piada vem do que os APRESENTADORES inventam, não de "
        "repetir a piada de um membro.\n"
        "- Cada destaque: 4 a 6 falas curtas de ping-pong, com pelo menos 2 piadas próprias. A última fala "
        "do destaque é o remate (a frase mais engraçada).\n"
        "- Crie UMA brincadeira recorrente (running gag) a partir de algo real do dia e volte a ela 2 ou 3 "
        "vezes no episódio, inclusive no final.\n"
        "- Dê apelidos engraçados e títulos de mentira aos personagens do dia (ex.: 'o engenheiro de "
        "gambiarra', 'o mártir da VPS'), sempre carinhosos e baseados no que fizeram.\n"
        "- Troque a seção 'resto dos assuntos' por uma rodada relâmpago: uma frase de fato + uma zoeira de "
        "meia linha para cada item.\n"
        "- Use <laugh> depois das melhores piadas (3 a 5 vezes no total), nunca em todas.\n"
        "- Evite frases de locutor tipo 'Passando para o restante' ou 'Grupo movimentado hoje'. Fale como "
        "dois amigos no bar comentando o dia.\n"
        "EXEMPLO DE RITMO (assunto inventado, só para mostrar o estilo):\n"
        "Caio: Gente, o fulano passou a tarde brigando com a impressora.\n"
        "Bia: Brigando como? Ela revidou?\n"
        "Caio: Revidou! Imprimiu a mesma página quarenta vezes, só pra provocar.\n"
        "Bia: Isso não é defeito, é vingança! <laugh>\n"
        "Caio: No fim o suporte mandou 'tenta desligar e ligar'. Cinco horas de drama pra isso.\n"
        "Bia: Esse suporte devia ganhar o Oscar de melhor roteiro curto.")

SIZE_BUSY = """Dia movimentado: o episódio pode ter até 3 minutos, NUNCA mais que isso. Passe por TODOS os assuntos relevantes do dia, ainda que de forma resumida (tretas, disputas, mudanças de guild/clã, anúncios, momentos engraçados): até 6 destaques de 2 ou 3 falas curtas e o "restante dos acontecimentos" com até 8 itens de uma frase. Falas curtas e vivas, os dois reagindo um ao outro; corte detalhe, não assunto."""
SIZE_CALM = """Episódio de uns 2 a 3 minutos no máximo. Seja enxuto: 3 destaques no máximo, cada um em poucas falas, e o "restante dos acontecimentos" em no máximo 4 itens bem curtos. Sem enrolação."""
DEPTH_BUSY = """Em dia movimentado, prefira cobrir cada assunto importante com uma ou duas falas curtas a deixar assuntos de fora; mantenha o humor em cima do que realmente foi dito."""
DEPTH_CALM = """Menos é mais: prefira 3 destaques bem contados (com contexto, quem fez o quê e como terminou) a muitos assuntos corridos. Cada destaque tem de 3 a 5 falas."""

PAST = """EPISÓDIOS QUE JÁ FORAM AO AR (o grupo riu muito). Use o MESMO formato, ritmo, energia e quantidade de assuntos. As piadas, comparações e apelidos têm que ser novos, e eles não são fonte de fatos de hoje:
<<<
{past}
>>>

"""

NOTES = """Você lê uma parte da conversa de um grupo de WhatsApp e anota TUDO que rendeu, para um podcast de zoeira que cobre o dia inteiro. Não deixe passar nada que a galera comentou.
Separe assim, e pule o que não houver:
GUERRA E TRETA DE LADO: quem contra quem, onde, quem ganhou e quem apanhou, placar, desculpas de quem perdeu, provocações de quem ganhou.
NOVIDADES: o que foi anunciado, lançado, adiado, quebrado ou consertado, por quem, e como a galera reagiu.
TRETA ENTRE PESSOAS: quem brigou com quem, por quê, o que cada um disse e como acabou.
ZOEIRA: piada, mico, confissão, safadeza, frase absurda.
OUTROS: o que mais foi comentado, uma linha cada.
Em cada item: a hora, quem, o contexto (o que levou àquilo) e de 1 a 3 falas reais copiadas letra por letra com o autor, com palavrão e tudo. Cada acontecimento é um item separado. Não invente e não opine. Use os nomes como estão.
Linhas "[áudio]" são áudios transcritos e "[imagem: ...]" são fotos. Sem link, telefone ou endereço. No máximo 5000 caracteres.

PARTE DA CONVERSA ({when}):
{block}
"""

PUNCH = """Você é roteirista de HUMOR de podcast brasileiro de resenha (estilo Porta dos Fundos, Hermes e Renato, Podpah). Abaixo está o roteiro de um podcast de grupo de WhatsApp com os FATOS certos, mas as falas estão sem graça: parecem locutor lendo lista. Reescreva as falas dos dois apresentadores para dar RISADA DE VERDADE, mantendo os fatos.

COMO FAZER RIR:
- Transforme cada destaque em cena: um conta, o outro reage com espanto, deboche ou grito e eles se zoam. Frases curtas, ritmo de stand-up, remate engraçado na última fala do destaque.
- A piada precisa ser ESPECÍFICA do que aconteceu (use os detalhes reais: nomes, número da porta, apelidos, falas citadas), nunca genérica tipo "foi um dia quente" ou "derreter a tomada". Piada que serviria para qualquer grupo está proibida.
- Técnicas: exagero absurdo e específico; falsa seriedade (narrar o perrengue como jornal policial, novela ou partida de futebol); dar apelido ao personagem do dia; um apresentador faz de conta que é o advogado, o médico ou o juiz do caso; resposta rápida que piora a piada do outro; uma brincadeira recorrente que volta 2 ou 3 vezes e fecha o episódio (callback).
- Escreva TODOS os números por extenso (ex.: "trezentas e noventa e oito mensagens", "sessenta"), nunca em algarismos, porque a voz lê o texto. Nunca use "Passando para o restante", "Fechamos por aqui" ou outras frases de locutor.
- Faça do placar uma zoeira curta, mas MANTENHA o total de mensagens (por extenso) e o nome de quem mais falou, sem recitar lista toda. Apague frases de locutor ("Grupo movimentado hoje", "Passando para o restante", "bancada").
- A "Frase do dia" vira um momento: um apresentador lê a frase real de forma teatral e o outro reage.
- Rodada relâmpago do restante: uma frase de fato + meia linha de zoeira por item.
- No campo "style" dê direção de interpretação que faça graça ("debochado", "fingindo seriedade", "rindo muito", "gritando indignado").
- EFEITO SONORO (campo "sfx"): {sfx_rule} Demais falas: "".
- Use <laugh> em 3 a 5 das melhores piadas, nunca em todas.

O DIA INTEIRO TEM QUE APARECER:
- Passe por tudo que mexeu com o grupo, nesta ordem de importância: guerra e treta de guild ou de lado (quem bateu, quem apanhou, placar se tiver, e o que cada lado falou depois), novidade do servidor ou do grupo (o que entrou, o que atrasou, o que quebrou e a reação da galera), treta e zoeira entre pessoas, e as pérolas soltas. Se está nas NOTAS e a galera falou bastante, não pode ficar de fora.
- Todo assunto chega com CONTEXTO: quem, o quê e por causa de quê, em meia frase, para quem não leu o grupo entender. Fala solta, sem dizer de onde veio, sai.
- Se a mesma história aconteceu ontem e continuou hoje, conte as duas partes juntas ("apanhou ontem e apanhou hoje de novo").
- {a} e {b} são DA TURMA e respeitam o assunto do grupo: se o grupo é de um jogo, eles jogam, sabem o que é guerra, guild e refino, e levam a sério. Proibido diminuir: "joguinho", "monstrinho", "pixel", "bonequinho", "gente desocupada". Zoe quem apanhou, quem chorou e quem falou merda, nunca o jogo.

LIMITES (não negociáveis):
- FATOS: só reconte o que está na TRANSCRIÇÃO. Os apresentadores podem exagerar na OPINIÃO e na COMPARAÇÃO, mas nunca afirmar que alguém disse ou fez algo que não aparece.
- LIBERADO, sem amenizar: palavrão, xingamento entre eles, putaria, duplo sentido, zoeira pesada com nome e o que a própria pessoa contou no grupo. As palavras "gay" e "LGBT" valem quando a graça é a situação ou a pessoa brincando consigo mesma. NÃO use orientação sexual, raça, religião ou doença como xingamento contra uma pessoa, nem lendo a fala de outro: use outra fala. "[censurado]" não se lê nem se adivinha. Nada sexual com criança, adolescente ou filho de ninguém.
- Assunto sobre o próprio podcast ou robô: ignore.
- Mantenha a mesma estrutura: saudação com o nome do grupo e boas-vindas ao podcast, total de mensagens e ranking dos DADOS (pode ser com graça, mas com os números certos), destaques, rodada relâmpago, fechamento com a despedida de sempre.
- Nomes exatamente como na lista de PESSOAS. Escreva para ser FALADO (números por extenso, sem emoji nem link).
- Tamanho: no máximo {words} palavras. Mesmos campos: speaker, style, transition, sfx, text, e "memory"{summary_note}.

{chosen}{past}GRUPO: {group}
PESSOAS: {people}
DADOS: {facts}

{material}

ROTEIRO ATUAL:
{script}

Devolva SOMENTE o JSON completo e reescrito, no mesmo formato.
"""

CHECK = """Confira o roteiro de um podcast de humor contra a conversa original. Você NÃO é o autor: não melhore, não amenize e não encurte piada. Aponte SÓ a fala que tem um destes problemas:
- afirma como fato, ou põe na boca de alguém, algo que não está na conversa (opinião, exagero óbvio e zoada dos apresentadores NÃO são problema);
- troca quem disse ou quem fez;
- junta dois acontecimentos separados como se fossem um;
- usa orientação sexual, raça, religião ou doença como xingamento contra uma pessoa, ou tem algo sexual envolvendo menor de idade;
- diminui o jogo ou o assunto do grupo ("joguinho", "monstrinho").{extra}
Palavrão, putaria e zoeira pesada são permitidos.
Para cada uma, reescreva a fala inteira no mesmo tom, engraçada e verdadeira, encaixando na anterior e na seguinte. Se não tiver conserto, use "text": "" para apagar.
Responda SOMENTE com JSON: {{"fix":[{{"i":3,"text":"..."}}]}}. Se estiver tudo certo: {{"fix":[]}}

DADOS (verdadeiros): {facts}

CONVERSA:
{material}

ROTEIRO (número da fala, quem fala, texto):
{script}
"""


def _json(raw: str) -> dict:
    d = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip())
    return d if isinstance(d, dict) else {}


def review(script, source: str, s, facts: str, copied: list[str]):
    """Troca só as falas com problema. Se a revisão quiser mexer em metade do roteiro, desconfia e ignora."""
    from . import script_writer as sw
    from .textutil import for_script

    fake = momentos.fake_quotes([t.text for t in script], source)
    extra = ""
    if fake:
        extra += "\n- estas falas citam entre aspas algo que não achei na conversa, confira: " + ", ".join(map(str, fake)) + ";"
    if copied:
        extra += "\n- repete expressão que já foi ao ar em outro episódio (troque por outra): " + "; ".join(f'"{c}"' for c in copied) + ";"
    try:
        body = "\n".join(f"{i}. {t.speaker}: {t.text}" for i, t in enumerate(script))
        fixes = _json(sw._generate(s, CHECK.format(facts=facts, material=source, script=body, extra=extra), json_mode=True,
                                   temperature=0.5, timeout_s=100)).get("fix") or []
        todo = {int(f["i"]): str(f.get("text") or "").strip() for f in fixes
                if isinstance(f, dict) and str(f.get("i", "")).isdigit() and int(f["i"]) < len(script)}
    except Exception as e:  # noqa: BLE001
        log.warning("revisão falhou (%s); fica o roteiro como está", str(e)[:120])
        return script
    if len(todo) > max(3, len(script) // 2):
        log.warning("a revisão quis mexer em %d de %d falas; ignorando", len(todo), len(script))
        return script
    for i, text in todo.items():
        if text:
            script[i].text = for_script(text)
    for i in sorted((i for i, text in todo.items() if not text and 1 < i < len(script) - 1), reverse=True):
        if script[i].transition and i + 1 < len(script):
            script[i + 1].transition = True
        del script[i]
    log.info("revisão: %d falas corrigidas", len(todo))
    return script


def _days(transcript: str) -> list[tuple[str, str]]:
    """Partes do dia com o rótulo de quando foram ("ontem 18:02 até ontem 23:50"), para ontem e hoje não se confundirem."""
    from . import script_writer as sw

    out, day, last, stamps = [], 0, -1, []
    blocks = sw.split_blocks(transcript, 30_000)
    for b in blocks:
        first = None
        for m in re.finditer(r"(?m)^\[(\d\d):(\d\d)\]", b):
            t = int(m[1]) * 60 + int(m[2])
            if t < last - 60:
                day += 1
            last = t
            first = first or (day, m[0][1:-1])
            end = (day, m[0][1:-1])
        stamps.append((first, end) if first else None)
    names = {0: "hoje", 1: "ontem", 2: "anteontem"}
    for b, st in zip(blocks, stamps):
        out.append((" até ".join(f"{names.get(day - d, 'antes')} {h}" for d, h in st) if st else "sem horário", b))
    return out


def notes(transcript: str, s) -> str:
    """O dia inteiro em notas, parte por parte (em paralelo, com a IA leve)."""
    from . import script_writer as sw

    def one(part):
        when, block = part
        key = hash((when, block))
        for attempt in range(2):
            if key in _notes:
                break
            try:
                _notes[key] = sw._generate(s, NOTES.format(when=when, block=block), timeout_s=80, light=True).strip()
                while len(_notes) > 60:
                    _notes.pop(next(iter(_notes)))
            except Exception as e:  # noqa: BLE001
                log.warning("notas: %s falhou (%s)", when, str(e)[:120])
                time.sleep(2)
        return f"--- {when} ---\n{_notes.get(key) or block[:5000]}"

    with ThreadPoolExecutor(max_workers=4) as ex:
        return "\n\n".join(ex.map(one, _days(transcript)))


def trim(script, limit: int = LIMIT):
    """Passou do tempo: saem itens da rodada relâmpago (última parte antes da despedida), do meio para o fim.
    As histórias, a abertura e a despedida ficam inteiras."""
    from . import script_writer as sw

    while sw.count_words(script) > limit:
        marks = [i for i, t in enumerate(script) if t.transition and i > 0]
        if len(marks) < 3 or marks[-1] - marks[-2] < 4:
            break
        a, b = marks[-2], marks[-1]
        del script[min(range(a + 1, b), key=lambda i: (bool(script[i].sfx), "<laugh>" in script[i].text, -i))]
    return script


def write(transcript: str, s, group: str, stats: dict, names: list[str] | None, words: int, sfx, recent: list[str] | None,
          liked: list[str] | None, weekly: dict | None = None, strict: bool = False,
          picks: list[str] | None = None, wanted: list[str] | None = None, hour: int = 19, memory: list[str] | None = None):
    """Roteiro completo de zoeira. `strict` (geração manual): ou a IA principal faz o humor, ou para com SemHumor.
    `picks`: histórias que o dono marcou no painel. `wanted`: pedaços de frase que ele escreveu, procurados na conversa."""
    from . import script_writer as sw

    facts, people = sw.build_facts(stats, s.top_title), ", ".join(names or []) or "(veja a transcrição)"
    long = len(transcript) > SHORT
    found = momentos.find(transcript, limit=30) if long else []
    day = ("(Abaixo estão NOTAS do dia inteiro, parte por parte, com as falas reais. Os números estão em DADOS.)\n"
           + notes(transcript, s)) if long else transcript
    chosen = list(picks or []) + [m.text for m in momentos.locate(transcript, [{"fala": w, "nota": 10} for w in wanted or []])]
    must = ("ESCOLHIDOS PELO DONO DO GRUPO (todos têm que entrar, com contexto):\n" + "\n\n".join(chosen) + "\n\n") if chosen else ""
    busy = int(stats.get("total") or 0) >= s.busy_messages
    prompt = sw.PROMPT.format(
        a=s.host_a, b=s.host_b, podcast=s.podcast_name, words=words, size_rule=SIZE_BUSY if busy else SIZE_CALM,
        depth_rule=DEPTH_BUSY if busy else DEPTH_CALM, transcript=must + day, people=people, group=group, greeting=sw.greeting_for(hour),
        top_title=s.top_title, sign_off=s.sign_off, facts=facts, weekly_block=sw.build_weekly(weekly), memory_block=sw.build_memory(memory),
        tone_block=TONE, sfx_rule=sw.sfx_rule(sfx), summary_block=sw.SUMMARY_BLOCK if s.text_summary else "",
        summary_schema=',"summary":"..."' if s.text_summary else "")
    laughs = ("\n\nONDE A GALERA MAIS RIU (conversa original, boa fonte de falas reais):\n" + momentos.material(found[:14])) if found else ""
    past = [*(liked or []), *[r for r in recent or [] if r not in (liked or [])]][:2]
    script, model, why = None, "", ""
    # no automático, a IA reserva é o último recurso; na mão, sem a principal não grava
    for main_only, wait in [(True, 0)] + [(True, w) for w in WAITS] + ([] if strict else [(False, 0)]):
        if wait:
            time.sleep(wait)
        try:
            draft = script or sw._parse(sw._generate(s, prompt, json_mode=True, temperature=0.95, timeout_s=120), s)
            script = draft
            payload = {"turns": [{"speaker": t.speaker, "style": t.style, "transition": t.transition, "sfx": t.sfx, "text": t.text}
                                 for t in draft], "memory": draft.memory, **({"summary": draft.summary} if draft.summary else {})}
            sw._used.model = ""
            funny = sw._parse(sw._generate(s, PUNCH.format(
                a=s.host_a, b=s.host_b, words=words, sfx_rule=sw.sfx_rule(sfx), group=group, people=people, facts=facts, chosen=must,
                material=("NOTAS DO DIA INTEIRO:\n" if long else "TRANSCRIÇÃO (consulta):\n") + day + laughs,
                past=PAST.format(past="\n---\n".join(past)) if past else "", script=json.dumps(payload, ensure_ascii=False),
                summary_note=' e "summary"' if draft.summary else ""), json_mode=True, temperature=1.0, timeout_s=150, main_only=main_only), s)
            if len(funny) < max(6, len(draft) // 2) <= len(draft):
                raise RuntimeError(f"o retoque devolveu só {len(funny)} falas")
            funny.memory, funny.summary = funny.memory or draft.memory, funny.summary or draft.summary
            script, model, why = funny, getattr(sw._used, "model", ""), ""
            break
        except Exception as e:  # noqa: BLE001
            why = f"{type(e).__name__}: {e}"[:160]
            log.warning("roteiro de zoeira falhou (%s)", why)
    if why or script is None:
        raise sw.SemHumor(f"humor falhou, parei antes de gravar: {why}")
    source = transcript if len(transcript) <= 240_000 else day + laughs
    script = trim(sw.fix_total(review(script, source, s, facts, []), stats))
    if sw.count_words(script) > LIMIT + 15:
        script = sw.fit_length(script, s, words)
    script = sw.limit_sfx(sw.polish(sw.fix_names(script, names or [], transcript)), sfx)
    script.model, script.punched, script.warn = model, True, ""
    script.moments = [{"when": m.when, "who": m.who, "text": m.text} for m in found]
    if model and model != s.text_model:
        script.warn = "A cota da IA principal acabou ou ela estava lotada: a IA reserva escreveu este, e costuma sair menos engraçado."
    return script
