"""Modo zoeira, refeito: garimpa os momentos mais absurdos do dia, escreve em cima da conversa original e só remenda o que estiver errado.

1. garimpo: o código acha onde a galera riu; a IA leve lê o dia todo e aponta o que é bizarro. Os dois viram pedaços da conversa ORIGINAL.
2. roteiro: a IA principal recebe só esses momentos (nada de resumo) e escreve.
3. revisão: devolve apenas as falas com problema. O resto fica como foi escrito."""
from __future__ import annotations

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor

from . import momentos

log = logging.getLogger("podcast.zoeira")
LIMIT = 440  # palavras: na voz natural dá perto de 3 minutos (485 deram 3min15)
WAITS = (65,)  # segundos antes de tentar a IA principal de novo (o limite por minuto passa sozinho)
SHORT = 14_000  # dia pequeno: a IA lê a conversa inteira, sem garimpo
_picks: dict[int, list[dict]] = {}

MINE = """Você garimpa material para um podcast de humor adulto. Leia esta parte da conversa de um grupo de WhatsApp de amigos e ache as falas mais engraçadas, absurdas, bizarras, sem noção, safadas ou constrangedoras: ameaça ridícula, desculpa esfarrapada, resposta que humilhou, confissão que ninguém pediu, briga por motivo idiota, duplo sentido, alguém pagando mico, contradição, frase que soa muito errada fora de contexto.
Muita coisa boa passa sem ninguém rir na hora: ache essas também. Ignore venda, regra, aviso, link e conversa técnica sem graça.

Responda SOMENTE com JSON: {{"momentos":[{{"fala":"a fala copiada letra por letra, sem o nome","nota":9}}]}}
De 4 a 10 momentos. Nota de 0 a 10: 10 é a que faria alguém chorar de rir ouvindo.

CONVERSA:
{block}
"""

WRITE = """Você escreve o podcast de zoeira de um grupo de WhatsApp de amigos. {a} e {b} são dois amigos desbocados que leram o grupo inteiro e estão contando, chorando de rir, as merdas que a galera falou. Quem ouve É a galera: eles se reconhecem, e a graça é ouvir o próprio nome e a própria frase sendo zoada.

MATERIAL: abaixo estão os momentos mais absurdos do dia, com a conversa original. {choose}

COMO CONTAR CADA MOMENTO (2 a 5 falas):
1. Uma frase situa: quem e o quê, de um jeito que até quem perdeu a conversa entende.
2. A fala REAL, com o nome de quem disse. Ela é a estrela: escolha a mais absurda e leia do jeito que foi escrita, com palavrão, sem resumir nem melhorar.
3. O outro reage àquela frase, como amigo reage: espanto, deboche, pergunta que desmonta ("tu tá me dizendo que..."), xingamento. A reação só pode existir para AQUELA frase. Se serviria para qualquer história, é fraca.
4. Se render, piora mais uma vez. Depois larga e vai para o próximo. Não explique a piada.

RAJADA, antes da última história: 4 a 6 OUTROS momentos bem curtos, um por fala, {a} e {b} alternando rápido. Cada fala tem o nome, a frase real (ou o mico) e uma patada de meia linha. É para caber muita gente do grupo. Não anuncie que é rajada: emende.

REGRAS DA GRAÇA:
- Piada dentro do assunto. Não compare com coisa de fora (carnaval, novela, futebol, ONU, telemarketing). Se der para perguntar "o que isso tem a ver?", corte.
- Um momento de cada vez. Nunca junte dois acontecimentos, nem se forem da mesma pessoa.
- Fala curta: até umas 25 palavras. Os dois se cortam, discordam e se zoam. {a} e {b} têm opinião e tomam partido.
- Conte como gente, não como jornal. Proibido: "destaque", "escândalo", "para fechar", "momento solene", "a braba", "frase do dia", "rodada relâmpago", "com a elegância de", "travaram uma batalha", "hospício", "caos", "pérola", "filósofo", "passando para".
- Palavrão, putaria, duplo sentido e zoeira pesada liberados e bem-vindos, sem amenizar. Malicie quando a frase der brecha.
- <laugh> em 3 a 5 falas, só onde é para rir mesmo.

O QUE NÃO PODE:
- Inventar. Fato, motivo, desfecho e frase entre aspas têm que estar no material. Exagere na opinião, nunca no acontecido. Não diga que alguém transou, traiu ou fez algo que não está escrito.
- Usar orientação sexual, raça, religião ou doença como xingamento contra uma pessoa, nem lendo a fala de outro: escolha outra fala. "Gay" e "LGBT" valem quando a graça é a situação ou a pessoa brincando consigo mesma. "[censurado]" não se lê nem se adivinha.
- Nada sexual com criança, adolescente ou filho de ninguém. Não zoe a aparência, nem morte, luto ou doença de verdade.
- Telefone, link, senha ou endereço. Assunto sobre o próprio podcast ou robô: ignore.

FORMATO:
- Abertura ({a}): UMA fala com o nome do grupo ({group}), já com uma provocação sobre algo que aconteceu hoje.
- Placar: UMA fala com o total de mensagens e quem mais falou ("{top_title}"), com os números dos DADOS e uma zoada. Nada de ranking completo.
- As histórias, com a rajada antes da última.
- Despedida: UMA ou duas falas, voltando na melhor piada do episódio, e avisando que amanhã tem mais {podcast}.
- Total: perto de {words} palavras, nunca mais de {top_words}. Números por extenso. Sem emoji. Nomes exatamente como em PESSOAS.
- "transition": true só na primeira fala de cada história, da rajada e da despedida. "style": direção curta de interpretação ("rindo", "indignado", "debochado", "cochichando").
- "sfx": {sfx_rule} Nas demais falas, "".
- "memory": 1 a 3 linhas com os assuntos e piadas de hoje.{summary_rule}
{liked}{recent}{weekly}
DADOS:
{facts}
PESSOAS: {people}

MATERIAL:
{material}

Antes de responder, leia tudo em voz alta na cabeça: a cada duas falas alguém do grupo tem que rir. Troque o que não passar.
Responda SOMENTE com JSON: {{"turns":[{{"speaker":"{a}","style":"rindo","transition":false,"sfx":"","text":"..."}}],"memory":"..."{summary_schema}}}
"""

CHECK = """Confira o roteiro de um podcast de humor contra a conversa original. Você NÃO é o autor: não melhore, não amenize e não encurte piada. Aponte SÓ a fala que tem um destes problemas:
- afirma como fato, ou põe na boca de alguém, algo que não está na conversa (opinião, exagero óbvio e zoada dos apresentadores NÃO são problema);
- troca quem disse ou quem fez;
- junta dois acontecimentos separados como se fossem um;
- usa orientação sexual, raça, religião ou doença como xingamento contra uma pessoa, ou tem algo sexual envolvendo menor de idade;
- piada que puxa um tema de fora, sem relação com o assunto da história.{extra}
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


def dig(transcript: str, s) -> list[momentos.Moment]:
    """Os melhores momentos do dia: onde a galera riu (código) + o que é absurdo (IA leve, lendo tudo)."""
    from . import script_writer as sw

    def one(block: str) -> list[dict]:
        key = hash(block)
        if key not in _picks:
            for attempt in range(2):
                try:
                    got = _json(sw._generate(s, MINE.format(block=block), json_mode=True, temperature=0.4, timeout_s=80, light=True)).get("momentos")
                    _picks[key] = [x for x in got or [] if isinstance(x, dict)]
                    while len(_picks) > 60:
                        _picks.pop(next(iter(_picks)))
                    break
                except Exception as e:  # noqa: BLE001
                    log.warning("garimpo: parte do dia falhou (%s)", str(e)[:120])
                    time.sleep(2)
        return _picks.get(key, [])

    with ThreadPoolExecutor(max_workers=4) as ex:
        picks = [p for ps in ex.map(one, sw.split_blocks(transcript)) for p in ps]
    laughs, found = momentos.find(transcript), momentos.locate(transcript, picks)
    log.info("garimpo: %d momentos de risada, %d achados pela IA (%d não existiam na conversa)", len(laughs), len(found), len(picks) - len(found))
    return momentos.merge(laughs, found, limit=30)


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


def trim(script, limit: int = LIMIT):
    """Passou do tempo: sai uma história INTEIRA do meio (a que menos fez rir), sem reescrever nenhuma piada.
    A primeira e a última história, a abertura e a despedida sempre ficam."""
    from . import script_writer as sw

    while sw.count_words(script) > limit:
        marks = [i for i, t in enumerate(script) if t.transition and i > 0]
        blocks = list(zip(marks, marks[1:]))  # a última marca é a despedida
        middle = blocks[1:-1]
        if len(blocks) < 4 or not middle:
            break
        a, b = min(middle, key=lambda ab: (sum(t.text.count("<laugh>") for t in script[ab[0]:ab[1]]), ab[0] - ab[1]))
        log.info("roteiro longo: saiu a história das falas %d a %d", a, b - 1)
        del script[a:b]
    return script


def write(transcript: str, s, group: str, stats: dict, names: list[str] | None, words: int, sfx, recent: list[str] | None,
          liked: list[str] | None, weekly: dict | None = None, strict: bool = False,
          picks: list[str] | None = None, wanted: list[str] | None = None):
    """Roteiro completo de zoeira. `strict` (geração manual): ou a IA principal escreve, ou para com SemHumor.
    `picks`: histórias que o dono marcou no painel. `wanted`: pedaços de frase que ele escreveu, procurados na conversa."""
    from . import script_writer as sw

    words = min(words, 390)  # alvo de 2min30 a 2min45
    facts = sw.build_facts(stats, s.top_title)
    asked = momentos.locate(transcript, [{"fala": w, "nota": 10} for w in wanted or []])
    found: list = []
    if picks or asked:
        chosen = list(picks or []) + [m.text for m in asked]
        source = "\n\n".join(f"### MOMENTO {i}\n{t}" for i, t in enumerate(chosen, 1))
        choose = (f"O DONO DO GRUPO escolheu a dedo estes {len(chosen)} momentos porque são os que a galera mais vai rir. Use TODOS: os mais "
                  "fortes viram história e os outros entram na rajada. Se forem poucos, conte melhor cada um e pule a rajada. O último tem que ser o melhor.")
    else:
        if len(transcript) <= SHORT:
            source = transcript
        else:
            found = dig(transcript, s)
            source = momentos.material(found[:20]) if len(found) >= 3 else transcript[-60_000:]
        n = "3" if words < 300 else "4"
        choose = (f"Escolha os {n} que mais fazem rir para contar como história, com pessoas variadas, e outros para a rajada. O primeiro tem que "
                  "ser forte e o último tem que ser o melhor. Não use os fracos só para encher.")
    prompt = WRITE.format(
        a=s.host_a, b=s.host_b, choose=choose, group=group, top_title=s.top_title, podcast=s.podcast_name, words=words, top_words=int(words * 1.1),
        sfx_rule=sw.sfx_rule(sfx), facts=facts, people=", ".join(names or []) or "(veja o material)", material=source,
        liked=sw.build_liked(liked), recent=sw.build_recent([x for x in recent or [] if x not in (liked or [])]), weekly=sw.build_weekly(weekly),
        summary_rule='\n- "summary": 4 a 6 tópicos curtos do dia, um por linha, começando com "• ".' if s.text_summary else "",
        summary_schema=',"summary":"..."' if s.text_summary else "")
    script, why = None, ""
    steps = [(True, 0)] + [(True, w) for w in WAITS] + ([] if strict else [(False, 0)])  # no automático, a reserva é o último recurso
    for main_only, wait in steps:
        if wait:
            time.sleep(wait)
        try:
            sw._used.model = ""
            got = sw._parse(sw._generate(s, prompt, json_mode=True, temperature=1.0, timeout_s=150, main_only=main_only), s)
            if len(got) < 2:
                raise RuntimeError(f"roteiro com só {len(got)} falas")
            script = got
            break
        except Exception as e:  # noqa: BLE001
            why = f"{type(e).__name__}: {e}"[:160]
            log.warning("roteiro de zoeira falhou (%s)", why)
    if script is None:
        raise sw.SemHumor(f"humor falhou, parei antes de gravar: {why}")
    model = getattr(sw._used, "model", "")
    copied = sw.repeated(script, (liked or []) + (recent or []), transcript, f"{group} {s.podcast_name} {s.sign_off} {facts}")
    script = sw.fix_total(review(script, source, s, facts, copied), stats)
    script = trim(script)
    if sw.count_words(script) > LIMIT + 15:  # sem histórias marcadas para tirar: pede para encurtar
        script = sw.fit_length(script, s, words)
    script = sw.limit_sfx(sw.polish(sw.fix_names(script, names or [], transcript)), sfx)
    script.model, script.punched = model, True
    script.warn = ""
    script.moments = [{"when": m.when, "who": m.who, "text": m.text} for m in found]
    if model and model != s.text_model:
        script.warn = "A cota da IA principal acabou ou ela estava lotada: a IA reserva escreveu este, e costuma sair menos engraçado."
    return script
