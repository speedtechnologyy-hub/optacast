"""Modo zoeira: poucas histórias bem contadas (5) e uma rodada relâmpago curta (4), nunca lista de manchetes.

1. pauta: a IA leve lê o dia parte por parte e lista cada acontecimento; o código confere as falas, acha onde a galera riu e define o que não pode faltar.
2. roteiro e retoque de humor: os mesmos dois passos e os mesmos textos daquele episódio, com a IA principal.
3. revisão: devolve apenas as falas com problema e no máximo 2 falas para história forte que ficou de fora."""
from __future__ import annotations

import dataclasses
import json
import logging
import random
import re
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from . import momentos

log = logging.getLogger("podcast.zoeira")
LIMIT = 480  # palavras: na voz natural dá perto de 3 minutos (533 deram 3min18). O troféu e o pagode entram depois
WAITS = (30,)  # segundos antes de tentar a IA principal de novo (o limite por minuto passa sozinho)
SHORT = 14_000  # dia pequeno: a IA lê a conversa inteira, sem notas
_items: dict[int, list[dict]] = {}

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
        "ironia, grito, 'peraí', 'não acredito'), e a graça vem das falas REAIS do grupo e da reação dos "
        "dois a elas, nunca de comparação inventada.\n"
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
        "quem estava no grupo e viu tudo.\n"
        "EXEMPLO DE RITMO (assunto inventado, só para mostrar o estilo):\n"
        "Caio: Gente, o fulano passou a tarde brigando com a impressora.\n"
        "Bia: Brigando como? Ela revidou?\n"
        "Caio: Revidou! Imprimiu a mesma página quarenta vezes, só pra provocar.\n"
        "Bia: Isso não é defeito, é vingança! <laugh>\n"
        "Caio: No fim o suporte mandou 'tenta desligar e ligar'. Cinco horas de drama pra isso.\n"
        "Bia: Esse suporte devia ganhar o Oscar de melhor roteiro curto.")

SIZE_BUSY = """Episódio de uns 3 minutos: o rolo das guilds e as brigas do dia contados como novela (10 a 14 falas), mais 3 histórias (2 a 4 falas curtas cada) e 5 ou 6 PÉROLAS. Cada fala traz um acontecimento NOVO do dia e a zoada em cima dele, sem conversa fiada. A galera cobra o que ficou de fora. Os dois CONTAM e COMENTAM o que rolou, não leem mensagem."""
SIZE_CALM = """Episódio de uns 2 a 3 minutos no máximo. Seja enxuto: 3 destaques no máximo, cada um em poucas falas, e o "restante dos acontecimentos" em no máximo 4 itens bem curtos. Sem enrolação."""
DEPTH_BUSY = """Conte cada destaque do começo ao fim: a situação, o que piorou, a fala real mais engraçada e como acabou, com os dois reagindo no meio. Assunto que só dá para citar em uma frase vai para a rodada relâmpago ou sai."""
DEPTH_CALM = """Menos é mais: prefira 3 destaques bem contados (com contexto, quem fez o quê e como terminou) a muitos assuntos corridos. Cada destaque tem de 3 a 5 falas."""

PAST = """EPISÓDIOS QUE JÁ FORAM AO AR (o grupo riu muito). Use o mesmo ritmo e energia, mas contando e comentando com as próprias palavras, sem ler mensagem. As piadas, comparações e apelidos têm que ser novos, e eles não são fonte de fatos de hoje. O que está neles JÁ FOI CONTADO: não repita nem relembre nada disso, nem para dizer "de novo". Fale só do material novo:
<<<
{past}
>>>

"""

DIG = """Você lê uma parte da conversa de um grupo de WhatsApp e lista TUDO que rendeu assunto, para um podcast de zoeira que cobre o dia inteiro. Não deixe passar nada: coisa rápida e aleatória da madrugada vale tanto quanto a treta grande.
Tipos:
- "guerra": guerra ou treta de guild ou de lado. Quem contra quem, quem ganhou, quem apanhou, placar, desculpa de quem perdeu, provocação de quem ganhou.
- "novidade": o que foi anunciado, lançado, adiado, quebrou ou foi consertado, e a reação da galera.
- "treta": briga entre pessoas, expulsão, saída, traição, cobrança. Quem, por quê, como acabou.
- "zoeira": piada, mico, confissão, safadeza, frase absurda ou sem noção.
- "outro": o que mais foi comentado.
{about}
Responda SOMENTE com JSON: {{"itens":[{{"hora":"03:12","tipo":"treta","quem":["Nome"],"titulo":"até 8 palavras","contexto":"1 ou 2 frases: quem, o quê, por causa de quê e como acabou","falas":["Nome: fala copiada letra por letra"],"nota":8}}],"perolas":[{{"hora":"03:12","fala":"Nome: frase copiada letra por letra","contexto":"o que estavam falando ou a quem respondeu, em meia frase","nota":9}}]}}
De 8 a 20 itens, um por acontecimento, sem juntar dois.
"perolas": de 10 a 20 frases soltas que fariam a galera gargalhar lendo de novo, mesmo sem ser assunto nenhum: putaria, duplo sentido, resposta atravessada, ditado inventado, xingamento criativo, confissão, resposta que humilhou. É o mais importante: leia linha por linha. Frase comum, aviso, preço ou reclamação sem graça NÃO é pérola. "falas": de 1 a 3, com palavrão e tudo. "nota" de 0 a 10: o quanto a galera do grupo ia rir ou se importar. Não invente. Nomes como estão na conversa. Sem link, telefone ou endereço. Ignore conversa sobre o próprio podcast.

PARTE DA CONVERSA ({when}):
{block}
"""

PUNCH = """Você é roteirista de HUMOR de podcast brasileiro de resenha (estilo Porta dos Fundos, Hermes e Renato, Podpah). Abaixo está o roteiro de um podcast de grupo de WhatsApp com os FATOS certos, mas as falas estão sem graça: parecem locutor lendo lista. Reescreva as falas dos dois apresentadores para dar RISADA DE VERDADE, mantendo os fatos.

COMO FAZER RIR:
- Transforme cada destaque em cena: um conta, o outro reage com espanto, deboche ou grito e eles se zoam. Frases curtas, ritmo de stand-up, remate engraçado na última fala do destaque.
- A piada precisa ser ESPECÍFICA do que aconteceu (use os detalhes reais: nomes, número da porta, apelidos, falas citadas), nunca genérica tipo "foi um dia quente" ou "derreter a tomada". Piada que serviria para qualquer grupo está proibida.
- Técnicas (no máximo duas no episódio inteiro, só se saírem naturais): falsa seriedade (narrar o perrengue como jornal policial, novela ou partida de futebol); dar apelido ao personagem do dia; um apresentador faz de conta que é o advogado, o médico ou o juiz do caso; resposta rápida que piora a piada do outro; uma brincadeira recorrente que volta 2 ou 3 vezes e fecha o episódio (callback).
- Escreva TODOS os números por extenso (ex.: "trezentas e noventa e oito mensagens", "sessenta"), nunca em algarismos, porque a voz lê o texto. Nunca use "Passando para o restante", "Fechamos por aqui" ou outras frases de locutor.
- COMECE PELA MELHOR HISTÓRIA: depois do oi, a primeira coisa que se ouve é a história mais engraçada do dia, nunca número. O placar vem só DEPOIS dela, em UMA fala de até 20 palavras: total de mensagens (por extenso) e quem mais falou, sem lista. Apague frases de locutor ("Grupo movimentado hoje", "Passando para o restante", "bancada").
- A "Frase do dia", se tiver, é uma das pérolas: nada de anunciar nem de ler com cerimônia.
- Rodada de pérolas: contexto curto + a frase real inteira. Conte a pérola como fofoca entre amigos, dizendo a situação: "O Fulano reclamou que tava com dor nas costas e o Beltrano respondeu: ..." PROIBIDO abrir com jeito de relatório: "Na discussão, Fulano mandou", "Após confissão de", "Zoando o Fulano, Beltrano soltou", "Fulano explicou", "Fulano mandou do nada". Se não dá para saber a situação, escolha outra. Não abra duas pérolas do mesmo jeito, e no máximo duas da mesma pessoa. Só comente quando a reação for tão boa quanto a frase.
- No campo "style" dê direção de interpretação que faça graça ("debochado", "fingindo seriedade", "rindo muito", "gritando indignado").
- EFEITO SONORO (campo "sfx"): {sfx_rule} Demais falas: "".
- TODA história termina numa patada desbocada em cima daquele mesmo assunto.
- Use <laugh> em 3 a 5 das melhores piadas, nunca em todas.

MENOS ASSUNTO, MAIS HISTÓRIA (vale mais que qualquer outra regra de formato):
- CONTAR E COMENTAR, NUNCA LER (a regra mais importante de todas; a galera reclamou que os dois parecem estar lendo as mensagens do grupo): os dois viram tudo acontecer e estão fofocando sobre isso. Contam com as PRÓPRIAS palavras ("o Fulano acordou com a macaca e falou que ia largar a guild", e não "Fulano mandou: vou largar a guild") e dão opinião, tomam partido, duvidam e zoam quem fez. Frase copiada do grupo só entra quando ela sozinha já é a piada: no máximo UMA por história, curta (até 12 palavras), encaixada no meio do que a pessoa está contando. No episódio inteiro, no máximo 8. Nunca duas falas seguidas com frase copiada, e nunca uma fala que seja só "Fulano mandou: frase".
- O ROLO DAS GUILDS vem na pauta em ordem de horário e é UMA história só, a maior do episódio (10 a 14 falas), com TODAS as brigas da pauta: quem aparece em várias tretas vira o personagem do dia, e cada briga dele entra (com quem foi, por quê e quem levou a melhor): quem brigou com quem, quem trocou de lado ou de líder, quem recrutou, quem apanhou, quem chorou e em que pé ficou. Ligue um fato no outro ("aí", "só que", "no que isso") para quem não leu entender a novela. Os dois comentam quem tá certo, quem tá com medo e o que vai dar merda amanhã.
- As outras HISTÓRIAS (3, as mais engraçadas) viram cenas de 2 a 4 falas curtas. Depois, 5 ou 6 PÉROLAS, cada uma com a situação e um comentário. A história mais engraçada do dia abre o episódio, seja de guild ou não. Assunto sério ou notícia sem graça: corta.
- Cada história anda assim: (1) a situação, simples, para quem não leu o grupo; (2) o outro pergunta ou duvida, e a coisa piora; (3) o detalhe mais absurdo, contado por quem viu; (4) os dois piram em cima DAQUELE detalhe, um piorando a piada do outro; (5) remate. Uma fala continua a anterior: quem responde usa algo que o outro acabou de dizer.
- Isto NÃO é piada, é locutor gritando: adjetivo no lugar da graça ("vergonha histórica", "puro ódio", "surra em alta definição", "coração de cristal", "calma de matador"), xingar no fim sem motivo, e fala que só dá a notícia com exclamação. Piada é uma imagem inesperada tirada do detalhe real.
- Número de mensagens, de áudios ou "quem mais falou de madrugada" só aparece no placar, UMA vez. Isso não é história nem pérola.
- QUEM FAZ RIR É O QUE A GALERA APRONTOU: o ponto alto de cada história é o que a pessoa fez ou respondeu, contado com o detalhe exato. O outro reage curto em cima DAQUILO, de preferência já emendando o que veio depois.
- PROIBIDA a piada forçada, em que o apresentador inventa uma cena ou comparação que não tem nada a ver: "se vier item vencido vai na delegacia do consumidor", "prato congelado de quatro queijos", "comeu até a letra do teclado", "Platão e Sócrates tomariam uma surra", "poesia barroca". No máximo UMA comparação em cada história, curta e que qualquer jogador do grupo entenda na hora. Na dúvida, corte a comparação e conte mais um detalhe do que aconteceu.
- SEM PAPO FURADO: pelo menos duas de cada três falas trazem coisa do grupo (um fato novo ou a opinião sobre um fato que acabou de ser contado). Fala só de apresentador, sem nada do grupo dentro, no máximo UMA por história, e só se for a piada mais forte dali. Corte as que só enchem: "calma, fulano", "conversa direito com o rapaz", "eu pago o que for", "compra um pastel e leva a conta", "sério?", "não acredito". O tempo que sobrar vira mais um acontecimento do dia.
- Teste cada fala: um amigo falaria isso rindo no áudio do grupo? Se parece texto de comediante de TV ou de redação, reescreva simples.
- Pontue como gente fala: ponto e interrogação na maioria. Exclamação em no máximo uma de cada quatro falas.

EXEMPLO DO NÍVEL ESPERADO (história inventada: copie o jeito, nunca o assunto nem as piadas):
{a}: O Fulano organizou churrasco, cobrou trinta conto de cada um, e na hora sumiu.
{b}: Sumiu com o dinheiro ou com a carne?
{a}: Com os dois. Aí onze da noite o filho da puta posta foto de picanha e diz que deu imprevisto.
{b}: Imprevisto o caralho, o imprevisto tava ao ponto, com farofa.
{a}: E o Beltrano, coitado, ficou duas horas no portão do cara. Segurando um pão de alho.
{b}: Duas horas, porra. Esse pão de alho já é dependente dele no imposto de renda. <laugh>

- Todo assunto chega com CONTEXTO: quem, o quê e por causa de quê, em meia frase, para quem não leu o grupo entender. Fala solta, sem dizer de onde veio, sai.
- NADA DE REPETIR: cada fato, pessoa e piada aparece uma vez só. Contou na história, não volta na rodada nem na despedida.
- "QUEM É QUEM" foi escrito pelo dono do grupo e é verdade: use os cargos, apelidos e rivalidades para zoar certo.
- Conte só o que está no material de agora. Ele começa logo depois do último episódio que foi ao ar. Nada de "lembra de ontem", "outra vez" ou "de novo" sobre coisa que não está aqui.
- {a} e {b} são DA TURMA e respeitam o assunto do grupo: se o grupo é de um jogo, eles jogam, sabem o que é guerra, guild e refino, e levam a sério. Proibido diminuir: "joguinho", "monstrinho", "pixel", "bonequinho", "gente desocupada". Zoe quem apanhou, quem chorou e quem falou merda, nunca o jogo.

LIMITES (não negociáveis):
- FATOS: só reconte o que está na TRANSCRIÇÃO. Os apresentadores podem exagerar na OPINIÃO e na COMPARAÇÃO, mas nunca afirmar que alguém disse ou fez algo que não aparece.
- LIBERADO, sem amenizar: palavrão, xingamento entre eles, putaria, duplo sentido, zoeira pesada com nome e o que a própria pessoa contou no grupo. As palavras "gay" e "LGBT" valem quando a graça é a situação ou a pessoa brincando consigo mesma. NÃO use orientação sexual, raça, religião ou doença como xingamento contra uma pessoa, nem lendo a fala de outro: use outra fala. "[censurado]" não se lê nem se adivinha. Nada sexual com criança, adolescente ou filho de ninguém.
- Assunto sobre o próprio podcast ou robô: ignore.
- Mantenha a mesma estrutura: oi curto com o nome do grupo, a melhor história, o placar em uma fala, as outras histórias (o rolo das guilds é a maior), as pérolas, fechamento NOVO a cada dia (veja FALAS GASTAS).
- Nomes exatamente como na lista de PESSOAS. Escreva para ser FALADO (números por extenso, sem emoji nem link).
- Tamanho: no máximo {words} palavras. Mesmos campos: speaker, style, transition, sfx, text, e "memory"{summary_note}.

{about}{chosen}{past}GRUPO: {group}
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
{missing}Responda SOMENTE com JSON: {{"fix":[{{"i":3,"text":"..."}}],"add":[{{"text":"..."}}]}}. Se estiver tudo certo, listas vazias.

DADOS (verdadeiros): {facts}
{about}
CONVERSA:
{material}

ROTEIRO (número da fala, quem fala, texto):
{script}
"""


def _cause(e: Exception) -> str:
    """Motivo curto da falha, para o painel dizer a coisa certa."""
    t = str(e).lower()
    if "api key not valid" in t or "api_key_invalid" in t or "permission_denied" in t or "api key expired" in t or "leaked" in t:
        return "chave"
    if "resposta vazia" in t:
        return "bloqueio"
    if "perday" in t or "per day" in t:
        return "cota-dia"
    if "429" in t or "resource_exhausted" in t or "quota" in t:
        return "cota-minuto" if "perminute" in t or "per minute" in t else "cota"
    if any(k in t for k in ("503", "unavailable", "overloaded", "high demand")):
        return "lotada"
    if any(k in t for k in ("timeout", "timed out", "deadline", "504")):
        return "demora"
    return "outro"


def _json(raw: str) -> dict:
    d = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip())
    return d if isinstance(d, dict) else {}


def _line_only(text) -> str:
    """Tira o "Caio:" que a IA às vezes repete no começo da fala (sairia na voz)."""
    return re.sub(r"^\s*(?:\d+\.\s*)?[A-ZÀ-Ú][\wÀ-ú]{1,15}:\s+(?=\S)", "", str(text or "").strip()) if text else ""


def left_out(items: list[dict], script) -> list[dict]:
    """Assuntos da pauta que o roteiro não citou: nenhuma fala tem a pessoa e o assunto juntos."""
    def words(t: str) -> set[str]:
        return {w[:6] for w in re.findall(r"[a-zà-ú0-9]{5,}", t.lower())}

    near = [" ".join(script[j].text for j in range(max(0, i - 1), min(len(script), i + 2))) for i in range(len(script))]
    said = [(t.lower(), words(t)) for t in near]
    out = []
    for x in items:
        who = [w.split()[0].lower() for w in x["who"] if w.split()]
        keys = words(x["titulo"] + " " + x["contexto"] + " " + " ".join(f.split(": ", 1)[-1] for f in x["falas"])) - {w[:6] for w in who}
        if not any((not who or any(w in low for w in who)) and len(keys & ws) >= 3 for low, ws in said):
            out.append(x)
    return out


_GUILD = re.compile(r"(?i)\b(guil\w*|guerra\w*|reds?|blues?|whites?|blacks?|exilad\w*|alian[çc]a\w*|l[íi]der\w*|recrut\w*|castelo\w*|coroa|drag[ãa]o|kit(?:ou|ar|aram)|expuls\w*|trai\w*|reserva|pvp|pk|afk|rinha|x1)\b")


def saga(items: list[dict], limit: int = 13) -> list[dict]:
    """O rolo das guilds: guerra, troca de líder, recrutamento, traição, caça. Os mais fortes, na ordem em que aconteceram."""
    hit = [x for x in items if x["tipo"] != "perola" and (x["tipo"] in ("guerra", "treta") or len(_GUILD.findall(x["titulo"] + " " + x["contexto"])) >= 2)]
    best = sorted(hit, key=lambda x: -(x["nota"] + (2 if x["tipo"] == "guerra" else 0)))[:limit]
    return [x for x in items if x in best]


_LER = re.compile(r"(?i)\b(mand\w+|solt\w+|respond\w+|diss\w+|fal\w+|avis\w+|explic\w+|emend\w+|entreg\w+|pistol\w+|lanç\w+|escrev\w+|jant\w+|conselho|desabaf\w+|fech\w+|declar\w+)\b[^.!?:]{0,45}:\s*\S")


def _reading(script, allowed: int = 7) -> list[int]:
    """Falas que só leem mensagem do grupo ("Fulano mandou: ..."). Algumas dão graça; seguidas ou demais, viram leitura de WhatsApp."""
    hit = [i for i, t in enumerate(script) if _LER.search(t.text) and not t.sfx]
    near = [i for i in hit if i - 1 in hit]
    return sorted(set(near) | set([i for i in hit if i not in near][allowed:]))


def review(script, source: str, s, facts: str, must: str = "", about: str = ""):
    """Troca só as falas com problema. Se a revisão quiser mexer em metade do roteiro, desconfia e ignora."""
    from . import script_writer as sw
    from .textutil import for_script

    fake = momentos.fake_quotes([t.text for t in script], source)
    extra = ""
    if fake:
        extra += "\n- estas falas citam entre aspas algo que não achei na conversa, confira: " + ", ".join(map(str, fake)) + ";"
    read = _reading(script)
    if read:
        extra += ("\n- estas falas parecem leitura de mensagem, e os dois têm que CONTAR e COMENTAR: " + ", ".join(map(str, read)) + ". Reescreva cada uma com as palavras do apresentador, "
                  "como quem viu e está fofocando, com opinião ou zoada, sem copiar a frase nem usar \"fulano mandou:\". Não mude o fato;")
    missing = ""
    if must:
        room = max(1, min(7, (LIMIT - sw.count_words(script)) // 19))
        missing = (f"FALTOU NO ROTEIRO: a galera vai cobrar os assuntos abaixo. Para os {room} mais engraçados que realmente não foram citados, escreva "
                   "em \"add\" UMA fala para cada, de até 24 palavras: conte o que rolou com as suas palavras, como fofoca, e já dê a sua opinião ou zoada. NÃO leia mensagem nem copie frase. Tem que dar para entender sem ter lido o grupo. Sem inventar fato.\n" + must + "\n\n")
    try:
        body = "\n".join(f"{i}. {t.speaker}: {t.text}" for i, t in enumerate(script))
        got = _json(sw._generate(s, CHECK.format(facts=facts, material=source, script=body, extra=extra, missing=missing, about=about),
                                 json_mode=True, temperature=0.6, timeout_s=80))
        fixes = got.get("fix") or []
        adds = [_line_only(a.get("text")) for a in got.get("add") or [] if isinstance(a, dict)][:6] if must else []
        todo = {int(f["i"]): _line_only(f.get("text")) for f in fixes
                if isinstance(f, dict) and str(f.get("i", "")).isdigit() and int(f["i"]) < len(script)}
    except Exception as e:  # noqa: BLE001
        log.warning("revisão falhou (%s); fica o roteiro como está", str(e)[:120])
        return script
    if len(todo) > max(3, len(script) // 2) + len(read):
        log.warning("a revisão quis mexer em %d de %d falas; ignorando", len(todo), len(script))
        todo = {}
    for i, text in todo.items():
        if text:
            script[i].text = for_script(text)
    for i in sorted((i for i, text in todo.items() if not text and 1 < i < len(script) - 1), reverse=True):
        if script[i].transition and i + 1 < len(script):
            script[i + 1].transition = True
        del script[i]
    end = next((i for i in range(len(script) - 1, 1, -1) if script[i].transition), len(script) - 1)  # antes da despedida
    put = 0
    for text in filter(None, adds):
        if sw.count_words(script) + len(text.split()) > LIMIT:
            break
        who = s.host_b if script[end + put - 1].speaker == s.host_a else s.host_a
        script.insert(end + put, sw.Turn(who, "debochado", for_script(text)))
        put += 1
    log.info("revisão: %d falas corrigidas, %d assuntos que faltavam entraram", len(todo), put)
    return script


def _days(transcript: str) -> list[tuple[str, str]]:
    """Partes do dia com o rótulo de quando foram ("ontem 18:02 até ontem 23:50"), para ontem e hoje não se confundirem."""
    from . import script_writer as sw

    out, day, last, stamps = [], 0, -1, []
    blocks = sw.split_blocks(transcript, 20_000)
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


_OFF = re.compile(r"(?i)cura gay|s[ií]ndrome de down|\bautis\w+|retardad\w+|mongol[oó]?i?d\w*")  # nem com o dono da frase brincando: não vira assunto


def agenda(transcript: str, s, about: str = "") -> list[dict]:
    """Tudo que aconteceu no dia, item por item, na ordem. Fala que não existe na conversa é descartada aqui."""
    from . import script_writer as sw

    def one(part):
        when, block = part
        key = hash((when, block, about))
        for attempt in range(2):
            if key in _items or (s.deadline and s.deadline - time.time() < 10):
                break
            try:
                got = _json(sw._generate(s, DIG.format(when=when, block=block, about=about), json_mode=True, temperature=0.3,
                                         timeout_s=90, light=True))
                gems = [{"hora": x.get("hora"), "tipo": "perola", "quem": [str(x["fala"]).split(":")[0]], "titulo": "", "contexto": str(x.get("contexto") or "solta no meio do papo"),
                         "falas": [x["fala"]], "nota": x.get("nota")} for x in got.get("perolas") or [] if isinstance(x, dict) and isinstance(x.get("fala"), str)]
                _items[key] = [x for x in got.get("itens") or [] if isinstance(x, dict) and str(x.get("contexto") or "").strip()] + gems
                while len(_items) > 80:
                    _items.pop(next(iter(_items)))
            except Exception as e:  # noqa: BLE001
                log.warning("pauta: %s falhou (%s)", when, str(e)[:120])
                time.sleep(3)
        return when, block, _items.get(key) or []

    with ThreadPoolExecutor(max_workers=4) as ex:
        parts = list(ex.map(one, _days(transcript)))
    out = []
    for when, block, items in parts:
        flat = momentos._bare(block).lower()
        first, _, last = when.partition(" até ")
        for x in items:
            hour = str(x.get("hora") or "")[:5]
            day = first.split(" ")[0] if not last or hour >= first[-5:] else last.split(" ")[0]
            said = [str(f).strip() for f in x.get("falas") or [] if isinstance(f, str)]
            said = [f for f in said if len(momentos._bare(f.split(": ", 1)[-1])) >= 3 and momentos._bare(f.split(": ", 1)[-1]).lower() in flat][:3]
            try:
                note = max(0.0, min(10.0, float(x.get("nota") or 0)))
            except (TypeError, ValueError):
                note = 5.0
            out.append({"when": f"{day} {hour}".strip(), "tipo": str(x.get("tipo") or "outro"), "nota": note, "falas": said,
                        "who": [str(w) for w in x.get("quem") or [] if isinstance(w, str)][:6],
                        "titulo": str(x.get("titulo") or "").strip()[:90], "contexto": str(x["contexto"]).strip()[:500]})
    out = [x for x in out if x["tipo"] != "perola" or x["falas"]]  # pérola que não existe na conversa sai
    out = [x for x in out if not _OFF.search(" ".join([x["titulo"], x["contexto"], *x["falas"]]))]
    log.info("pauta: %d acontecimentos e pérolas no dia", len(out))
    return out


def _line(x: dict) -> str:
    return f"[{x['when']}] {x['tipo'].upper()} (nota {x['nota']:g}) {x['titulo']}: {x['contexto']}" + "".join(f'\n   > {f}' for f in x["falas"])


TROPHY = """Você escreve o final de um podcast de humor de um grupo de WhatsApp: o "Troféu Vacilão do Dia".
Leia o roteiro de hoje e escolha UMA pessoa: quem passou a maior vergonha ou fez o maior vacilo. {star}Do vencedor, escolha o vacilo com mais CENA, que dá para imaginar e cantar (ele fez tal coisa e se deu mal). Conte por um ângulo novo, sem repetir as palavras nem a piada que já está no roteiro. O vencedor é quem FEZ o vacilo, nunca quem só contou, comentou ou zoou ("o Beltrano entregou que o Fulano fugiu": o vacilo é do Fulano). Se quem fez não tem nome, escolha outra pessoa. Use SOMENTE o que está no roteiro.{last}
- "premio": fala de {a}, até 28 palavras: anuncia o Troféu Vacilão do Dia, diz o nome e o motivo, como locutor de premiação sem vergonha na cara. Não repita piada que já está no roteiro.
- "reacao": fala de {b}, até 20 palavras: zoa o vencedor em cima do motivo, com a piada mais forte.
- "deixa": fala de {a}, até 12 palavras: {cue}
Regras: português do Brasil falado, palavrão liberado. Não use orientação sexual, raça, região, religião ou doença como xingamento, nem nada sexual com menor de idade. Não invente fato. Não zoe trabalho, doença ou morte de verdade. Nada de "viciado" ou "viciados". Conte o motivo com as mesmas palavras, nomes e marcas do roteiro, sem contar mensagens: se lá diz que foi uma empresa, não cite outra.
{about}
Responda SOMENTE com JSON: {{"quem":"","premio":"","deixa":"","reacao":""}}

O QUE ACONTECEU DE VERDADE (confira aqui quem fez o quê):
{facts}

ROTEIRO:
{script}
"""


SONG = """Você é letrista de pagode de zoeira, desbocado e engraçado de verdade. Um grupo de amigos no WhatsApp deu hoje o "Troféu Vacilão do Dia" para {who}. Escreva TRÊS letras diferentes zoando ele, cada uma com uma ideia de piada diferente.
O QUE ELE FEZ (fato de verdade, a letra inteira é sobre isto): {prize}
{joke}
COMO SE ESCREVE: primeiro ache a PIADA, depois a rima. A estrofe é uma piada contada em 4 linhas: duas contam o que ele fez, a terceira prepara e a quarta é a rasteira. Leia em voz alta sem cantar: se um amigo contasse assim na mesa do bar, alguém ria? Se não, jogue fora. Use palavra simples do dia a dia e frase que gente fala de verdade.
Letras do nível certo (outros assuntos; copie o jeito, nunca as frases):
1) O cara é careca e acordou às quatro xingando. Versos: "Quatro da madrugada" / "o Fulano levantou" / "Não tem cabelo pra pentear" / "pra que que esse puto acordou?" Refrão: "Ê, Fulano! Larga o zap, Fulano!" / "Nem o galo te aguentou!" / "Ê, Fulano! Passa um pano na careca" / "que o sol ainda não chegou!"
2) O cara jurou que ia parar de beber. Versos: "O Fulano jurou pra mãe" / "que não bebia mais não" / "Quando deu onze da noite" / "tava abraçado no portão" Refrão: "Ê, Fulano! Solta o portão, Fulano!" / "Que ele não é teu irmão!" / "Ê, Fulano! Larga o cachorro, Fulano!" / "Que ele só quer teu macarrão!"
3) O cara gastou tudo numa espada que não presta. Versos: "Juntou grana o ano inteiro" / "pra comprar uma espada" / "Foi bater no primeiro bicho" / "e o bicho deu foi risada" Refrão: "Ê, Fulano! Troca essa espada, Fulano!" / "Que a tua tá bem pior!" / "Ê, Fulano! Bate de chinelo, Fulano!" / "Que a tua mãe bate melhor!"
Repare: em todas dá para VER a cena, a última linha surpreende, e o refrão dá um conselho absurdo que continua a mesma piada.
NÃO TEM GRAÇA e está proibido: linha que só está ali para rimar; frase torta que ninguém fala ("banir não faz tu vencer"); dizer que ele apanhou, perdeu ou passou vergonha sem mostrar a cena ("te amassou bonito", "te pôs pra correr"); resumir o dia ("centenas de mensagens", "chamando os manos"); adjetivo ou título solto ("surto sem explicação", "rei do vacilão"); lista do que ele falou; "vai dormir"; palavrão sem piada junto.
- "versos": 4 linhas que contam a cena em ordem. A linha 2 rima com a 4.
- "refrao": 4 linhas que o grupo vai repetir para zoar. A linha 1 chama por ele duas vezes ("Ê, {who}! [conselho debochado ligado ao vacilo], {who}!") e a 3 chama de novo com outro conselho pior. As linhas 2 e 4 são o remate e rimam entre si.
Regras:
- Cada linha tem de 5 a 9 sílabas, NUNCA mais (as que chamam o nome podem ter até 12): "Quatro da madrugada" tem 7. Conte nos dedos. Fácil de cantar, termina em palavra forte, com vogal aberta que dê para segurar. Rima de verdade, nunca a mesma palavra.
- Português do Brasil falado, palavrão e duplo sentido liberados, exagero de piada também. Não afirme fato novo sobre ele e não diga que alguém fez sexo ou traiu.
- Nada de orientação sexual, raça, região, religião, doença ou menor de idade na zoeira. Não zoe trabalho, doença ou morte de verdade.
- Letra original: não copie nem parodie música que existe. Sem algarismo, sigla, emoji ou outro nome de pessoa além dos que estão no fato.
{about}
Responda SOMENTE com JSON: {{"letras":[{{"versos":["","","",""],"refrao":["","","",""]}}]}}
"""


def _rhyme(a: str, b: str) -> bool:
    """Rima de ouvido: do último som forte até o fim ("cama" com "chama", "bolado" com "fechado"), sem repetir a palavra."""
    def tail(t: str) -> tuple[str, str]:
        raw = (re.findall(r"[^\W\d_]+", t.lower()) or [""])[-1]
        w = re.sub(r"([qg])u(?=[ei])", r"\1", (_words(raw) or [""])[0])
        strong = bool(re.search(r"([rlz]|[iu]|[áéíóúâêôãõ][oes]?m?s?|[aeo][iu]s?)$", raw))  # tônica no fim: "beber", "portão", "café"
        return w, (re.findall(r"[aeiou]+[^aeiou]*$" if strong else r"[aeiou]+[^aeiou]+[aeiou]+[^aeiou]*$", w) or [w])[0]

    def last(t: str) -> str:  # "bebida" -> "ida": só o que vem da última vogal forte
        w, end = tail(t)
        m = re.search(r"[aeiou]+[^aeiou]+[aeiou]+[^aeiou]*$", end)
        return m[0] if m else end

    a_word, b_word = tail(a)[0], tail(b)[0]
    return len(a_word) > 1 and len(b_word) > 1 and a_word != b_word and last(a) == last(b)


def _fresh_end(script, recent: list[str], group: str):
    """A despedida não pode ser a de um episódio recente, nem com outras palavras."""
    old = [set(_words(x)) for r in recent for x in r.splitlines()[-3:]]
    for t in script[-2:]:
        w = set(_words(t.text))
        if len(w) >= 6 and any(len(w & o) >= .55 * len(w) for o in old):
            t.text = random.choice(("Amanhã tem mais vergonha alheia. Se comportem, ou não, que eu preciso de assunto!", "Quem escapou hoje, que se cuide: amanhã eu volto!",
                                    f"Falou, {group}! Continuem fazendo merda, que eu continuo contando!"))
    return script


def _call_clips(script, real: list[dict], s) -> None:
    """Cada áudio real toca uma vez, na hora em que é chamado. Se a IA esqueceu, alguém chama antes de um assunto novo."""
    from . import script_writer as sw

    names, seen = {c["sfx"]: c for c in real}, set()
    for i, t in enumerate(script):
        if t.sfx.startswith("audio_"):
            c = names.get(t.sfx)
            if not c or t.sfx in seen or i >= len(script) - 1 or c["who"].split()[0].lower() not in " ".join(x.text for x in script[max(0, i - 1):i + 1]).lower():
                t.sfx = ""
            else:
                seen.add(t.sfx)
    for c in real:
        if c["sfx"] in seen:
            continue
        spots = [i for i, t in enumerate(script) if t.transition and i > 3 and not script[i - 1].sfx]
        if spots:
            i = spots[-1] if len(spots) < 3 else spots[len(spots) // 2]
            who = s.host_b if script[i - 1].speaker == s.host_a else s.host_a
            script.insert(i, sw.Turn(who, "segurando o riso", f"E escuta só o áudio que {c['who'].split()[0]} mandou no grupo.", False, c["sfx"]))


EDIT = """Você é o cara mais chato e mais engraçado da roda de samba. Estas letras de zoeira são sobre {who}, que fez isto: {prize}

{letras}

1. Escolha a letra com a melhor PIADA: dá para ver a cena, a quarta linha surpreende e só serve para este caso.
2. Conserte a escolhida. Troque sem dó toda linha que está ali só para rimar, que ninguém falaria daquele jeito, que só diz que ele se deu mal sem mostrar nada, ou que não se entende de primeira. A quarta linha tem que ser a mais engraçada da estrofe, e o refrão continua a mesma piada com conselho absurdo.
Exemplo do nível (outro assunto): "Foi bater no primeiro bicho" / "e o bicho deu foi risada".
Mantenha: 4 versos e 4 linhas de refrão, de 5 a 9 sílabas (as que chamam o nome, até 12), linha 2 rimando com a 4 nas duas partes, o nome dele no refrão. Não invente fato sério, e nada de orientação sexual, raça, religião ou doença.
Responda SOMENTE com JSON: {{"melhor":0,"letra":{{"versos":["","","",""],"refrao":["","","",""]}}}}
"""


def letra(who: str, prize: str, joke: str, s, about: str = "") -> dict:
    """A letra do pagode do dia: a IA escreve três por vez, o código descarta as tortas e a IA escolhe a mais engraçada. {} = sem letra."""
    from . import script_writer as sw
    from .canto import _syl

    name = re.sub(r"[^\w\s-]", "", who).strip()
    ask = SONG.format(who=name, prize=prize, joke=f"A piada que já fizeram (não repita): {joke}" if joke else "", about=about)

    def check(one: dict) -> tuple[dict, str]:
        clean = lambda k: [re.sub(r"[^\w\s,'!?-]", "", " ".join(str(x).split())) for x in (one.get(k) or [])[:4]]
        v, r = clean("versos"), clean("refrao")
        lines = v + r
        bad = ("faltou linha" if len(v) != 4 or len(r) != 4 else
               "linha curta ou comprida" if any(not 4 <= _syl(x) <= (13 if x in (r[0], r[2]) else 10) for x in lines) else
               "palavra proibida" if any(_NO.search(x) or re.search(r"\d", x) for x in lines) else
               "sem o nome" if name.split()[0].lower() not in " ".join(r).lower() else
               "sem graça" if re.search(r"(?i)centenas de|sem explica|rei d[oa] vacil|que vergonha|vai dormir|amassou bonito|p[ôo]s pra correr", " ".join(lines)) else
               "não rima" if not (_rhyme(v[1], v[3]) and _rhyme(r[1], r[3])) else "")
        return {"versos": v, "refrao": r}, bad

    good: list[dict] = []
    spare: list[dict] = []  # boa em tudo, só sem rima: melhor cantar ela do que nada
    for _ in range(3):
        if len(good) >= 2 or (s.deadline and s.deadline - time.time() < 10):
            break
        try:
            d = _json(sw._generate(s, ask, json_mode=True, temperature=1.1, timeout_s=45))
        except Exception as e:  # noqa: BLE001
            log.warning("pagode: %s", str(e)[:140])
            continue
        for one in [x for x in d.get("letras") or [d] if isinstance(x, dict)][:4]:
            new, bad = check(one)
            if bad:
                log.warning("pagode: letra recusada: %s", bad)
            if bad in ("", "não rima"):
                (spare if bad else good).append(new)
    pool = good or spare
    if not pool:
        return {}
    try:  # segunda leitura, de quem é chato: escolhe a melhor e troca as linhas fracas
        show = "\n\n".join(f"LETRA {i}:\n" + "\n".join(x["versos"] + x["refrao"]) for i, x in enumerate(pool))
        got = _json(sw._generate(s, EDIT.format(who=name, prize=prize, letras=show), json_mode=True, temperature=0.8, timeout_s=45))
        i = int(got.get("melhor") or 0)
        best = pool[i] if 0 <= i < len(pool) else pool[0]
        new, bad = check(got.get("letra") if isinstance(got.get("letra"), dict) else {})
        return new if not bad else best
    except Exception as e:  # noqa: BLE001
        log.warning("pagode: não deu para revisar (%s); vai a primeira", str(e)[:100])
        return pool[0]


def _strangers(text: str, source: str) -> list[str]:
    """Nomes próprios no meio da frase que não aparecem no roteiro: sinal de fato trocado ou inventado."""
    known = set(_words(source)) | {"trofeu", "vacilao", "dia", "pagode", "ano", "novo", "reveillon", "deus", "jesus", "maestro", "brasil", "oscar"}
    return [w for w in re.findall(r"(?<![.!?:\"'“] )(?<!^)\b[A-ZÀ-Ú][\wÀ-ú]{2,}", re.sub(r"<[^>]+>", "", text)) if not set(_words(w)) <= known]


def _stars(items: list[dict]) -> list[str]:
    """Quem mais se meteu em treta no dia, do maior para o menor. É de quem a galera espera a zoeira."""
    score: dict[str, float] = {}
    for x in items:
        if x["tipo"] == "perola":
            continue
        for w in dict.fromkeys(x["who"]):
            score[w] = score.get(w, 0) + (2 if x["tipo"] in ("guerra", "treta") else 1) * (.5 + x["nota"] / 10)
    return sorted((w for w in score if w.strip()), key=lambda w: -score[w])[:6]


def _did_it(who: str, prize: str, facts: str, s) -> bool:
    """Confere com a IA leve se o premiado fez mesmo aquilo ou se só contou a fofoca. Sem resposta, vale o que foi escrito."""
    from . import script_writer as sw

    try:
        got = _json(sw._generate(s, f"FATOS:\n{facts}\n\nPRÊMIO: {prize}\n\nQuem FEZ o que o prêmio descreve, segundo os FATOS? Quem só contou, comentou, zoou ou fez a acusação não conta. "
                                 f"Responda SOMENTE com JSON: {{\"quem_fez\":\"nome ou descrição\",\"foi_o_premiado\":true}}, onde foi_o_premiado diz se foi {who}.", json_mode=True, temperature=0.0, timeout_s=25, light=True))
        return got.get("foi_o_premiado") is not False
    except Exception as e:  # noqa: BLE001
        log.warning("troféu: não deu para conferir (%s)", str(e)[:100])
        return True


def _again(text: str, script) -> bool:
    """A fala repete quase igual outra que já está no roteiro?"""
    w = {x for x in _words(text) if len(x) > 3}
    return bool(w) and any(len(w & set(_words(t.text))) >= .6 * len(w) for t in script)


def _no_ranking(script):
    """Contagem de mensagem só no placar: "fulano mandou duzentas mensagens de madrugada" não é história."""
    seen, out = False, []
    for i, t in enumerate(script):
        count = re.search(r"(?i)\b(\w*[ce]ntas|\w*enta|vinte|dez|quinze|mil|\d+)\b[^.!?]{0,25}\b(mensage\w+|[áa]udios?|recados?|figurinhas?|fotos?)\b", t.text)
        if count and seen and 1 < i < len(script) - 2 and not t.sfx:
            if t.transition and i + 1 < len(script):
                script[i + 1].transition = True
            continue
        seen = seen or bool(count)
        out.append(t)
    script[:] = out
    return script


SEW = """Este é o roteiro de um podcast de zoeira de um grupo de jogo. Ele ficou bom, mas contou o ROLO DAS GUILDS pela metade, e é o que a galera mais quer ouvir. Devolva o roteiro INTEIRO com essa história completa.
- Conte o rolo das guilds como UMA novela de 10 a 14 falas curtas seguidas, no lugar onde ele já aparece: use os fatos abaixo na ordem, um puxando o outro ("aí", "só que", "no que isso"). Quem trocou de lado, quem virou líder, quem recrutou contra quem, quem apanhou, quem acusou quem e em que pé ficou.
- {a} e {b} CONTAM e COMENTAM com as próprias palavras, como quem viu e está fofocando: dão opinião, tomam partido, zoam quem se deu mal. NÃO leem mensagem nem usam "fulano mandou: frase".
- Para caber, apague falas fracas: contagem de mensagens ou de áudios fora do placar, notícia sem graça e pérola sem situação. Mantenha a fala do placar e de 4 a 5 pérolas boas. O resto do roteiro fica igual, inclusive o campo "sfx".
- Não invente fato e não troque quem fez o quê. Nada de orientação sexual, raça, religião ou doença como xingamento. No máximo {words} palavras no total.
{about}
ROLO DAS GUILDS (fatos verdadeiros, em ordem):
{facts}

ROTEIRO:
{script}

Devolva SOMENTE o JSON completo, no mesmo formato.
"""


def sew(script, rolo: list[dict], s, about: str = "", words: int = LIMIT):
    """Se o roteiro pulou boa parte do rolo das guilds, a IA reescreve só essa história, inteira. Falhou, fica como estava."""
    from . import script_writer as sw

    gone = left_out(rolo, script)
    if len(rolo) < 3 or len(gone) < max(2, len(rolo) // 3):
        return script
    try:
        data = {"turns": [{"speaker": t.speaker, "style": t.style, "transition": t.transition, "sfx": t.sfx, "text": t.text} for t in script], "memory": script.memory}
        new = sw._parse(sw._generate(s, SEW.format(a=s.host_a, b=s.host_b, words=words, about=about, facts="\n".join(_line(x) for x in rolo),
                                                   script=json.dumps(data, ensure_ascii=False)), json_mode=True, temperature=0.9, timeout_s=100), s)
        if len(new) < len(script) * .7 or len(left_out(rolo, new)) >= len(gone):
            raise RuntimeError(f"devolveu {len(new)} falas e não cobriu mais assuntos")
        for k in ("memory", "summary"):
            setattr(new, k, getattr(script, k, "") or getattr(new, k, ""))
        log.info("rolo das guilds: faltavam %d de %d assuntos, agora %d", len(gone), len(rolo), len(left_out(rolo, new)))
        return new
    except Exception as e:  # noqa: BLE001
        log.warning("rolo das guilds: fica como estava (%s)", str(e)[:140])
        return script


def homenagem(script, s, about: str = "", pagode: str = "", last: str = "", facts: str = "", stars: list[str] | None = None):
    """Troféu Vacilão do Dia antes da despedida. `pagode`: som que toca logo depois. Se a IA falhar, o episódio sai sem."""
    from . import script_writer as sw
    from .sounds import is_base
    from .textutil import for_script

    band = is_base(pagode)
    text = "\n".join(f"{t.speaker}: {t.text}" for t in script)
    end = next((i for i in range(len(script) - 1, 1, -1) if script[i].transition), len(script) - 1)
    end = max(end, len(script) - 2)  # a despedida são as últimas falas
    host = s.host_b if script[end - 1].speaker == s.host_a else s.host_a
    other = s.host_a if host == s.host_b else s.host_b
    gone = set(_words(last))  # quem ganhou ontem descansa
    stars = [n for n in stars or [] if not (_words(n) and _words(n)[0] in gone) and n.split()[0].lower() in text.lower()][:3]
    star = (f"O personagem do dia é {stars[0]}: foi quem mais se meteu em treta, e é ele que a galera quer ver zoado. O troféu é dele. "
            + (f"Só se ele não tiver feito vacilo nenhum, vai para {' ou '.join(stars[1:])}. " if stars[1:] else "")) if stars else ""
    ask = TROPHY.format(star=star, last=f" Quem ganhou no último episódio não pode ganhar de novo (foi assim: {last})." if last else "", a=host, b=other, about=about, script=text, facts=facts or "(só o roteiro)", cue="chama o pagode em homenagem ao vencedor, falando o nome dele." if pagode else "o remate mais engraçado sobre ele.")
    low = text.lower()
    for _ in range(3):
        try:
            d = _json(sw._generate(s, ask, json_mode=True, temperature=1.0, timeout_s=45))
            who = str(d.get("quem") or "").strip()
            prize, cue = _line_only(d.get("premio")), _line_only(d.get("deixa"))
            if not who or who.split()[0].lower() not in low or not 5 <= len(prize.split()) <= 45 or not cue:
                raise ValueError("troféu fora do combinado")
            if last and _words(who) and _words(who)[0] in gone:
                raise ValueError("o mesmo de ontem")
            joke = _line_only(d.get("reacao"))
            if not _did_it(who, prize, facts or text, s):
                raise ValueError(f"{who.split()[0]} não é quem fez o vacilo")
            if _again(joke, script):
                joke = ""
            if new := _strangers(f"{prize} {cue}", text):
                raise ValueError(f"o troféu citou algo que não está no roteiro: {new}")
            joke = "" if _strangers(joke, text) else joke
            add = [sw.Turn(host, "locutor de premiação, debochado", for_script(prize), True)]
            if joke:
                add.append(sw.Turn(other, "gargalhando", for_script(joke)))
            add.append(sw.Turn(host if joke else other, "animado, chamando a música", for_script(cue), False, pagode))
            if band:
                script.song = letra(who, prize, joke, dataclasses.replace(s, deadline=time.time() + 130), about)
                script.no_song = "" if script.song else "a IA não entregou uma letra que preste"
            script[end:end] = add
            return script
        except Exception as e:  # noqa: BLE001
            log.warning("troféu: %s", str(e)[:140])
            if s.deadline and s.deadline - time.time() < 12:
                break
    script.no_song = "não houve troféu" if band else ""
    return script


def _words(t: str) -> list[str]:
    """Palavras em minúscula e sem acento."""
    t = "".join(c for c in unicodedata.normalize("NFD", re.sub(r"<[^>]+>", "", t).lower()) if not unicodedata.combining(c))
    return re.findall(r"\w+", t)


_SWEAR = re.compile(r"(?i)\b(pica|pau|piroca|rola|giromba|cu|bunda|raba|porra|caralh\w*|fud\w+|fod\w+|put[ao]\w*|merda|buceta|corn\w+|broch\w+|zona|gozo\w*|mam[ao]\w*|punhet\w*|virgem|virgens|[óo]rf[ãa]o)\b")
_NO = re.compile(r"(?i)\b(gay|viad\w*|bich\w+|sapat\w+|trave\w+|macac\w+|pret[ao]|negr\w+|autist\w+|retardad\w+|mongol\w*|baian\w+|paraib\w+|censurado)\b")


def pearls(items: list[dict], limit: int = 14) -> list[tuple[dict, str]]:
    """As frases reais mais engraçadas do dia: zoeira com palavrão ou duplo sentido pesa mais. Xingamento preconceituoso fica fora."""
    out, seen = [], set()
    for x in items:
        for f in x["falas"]:
            said = f.split(": ", 1)[-1].strip()
            key = momentos._bare(said).lower()
            if not 8 <= len(said) <= 140 or key in seen or _NO.search(said):
                continue
            seen.add(key)
            score = x["nota"] + {"perola": 3, "zoeira": 2.5, "treta": 1.5}.get(x["tipo"], 0) + (3 if _SWEAR.search(said) else 0) + (1 if 18 <= len(said) <= 90 else 0)
            out.append((score, x, f))
    out.sort(key=lambda t: -t[0])
    many: dict[int, int] = {}
    keep = []
    for _s, x, f in out:  # até duas do mesmo acontecimento
        many[id(x)] = many.get(id(x), 0) + 1
        if many[id(x)] <= 2:
            keep.append((x, f))
    return keep[:limit]


def _quoted(fala: str, script) -> bool:
    """A pérola está no roteiro? (quase inteira: a fala pode ter ganhado acento ou vírgula)"""
    want = _words(fala.split(": ", 1)[-1])
    return any(sum(w in have for w in want) >= len(want) * .75 for have in (set(_words(t.text)) for t in script))


def _must(items: list[dict], limit: int = 14) -> list[dict]:
    """O que não pode faltar: guerra e novidade pesam mais, e quem não tem fala real pesa menos."""
    weight = {"guerra": 2.5, "novidade": 1.0, "treta": 1.0, "zoeira": 0.5}
    return sorted([x for x in items if x["tipo"] != "perola"], key=lambda x: -(x["nota"] + (1.5 if re.search(r"(?i)expuls|k[ic]+k|banid|removid", x["titulo"] + x["contexto"]) else 0) + weight.get(x["tipo"], -1.5) + (0.5 if x["falas"] else -0.5)))[:limit]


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


OPENINGS = ("o outro entra com a fofoca mais quente do dia, sem aguentar esperar", "a primeira história entra como narração de futebol, com o placar da maior treta do dia",
            "a primeira história entra como plantão urgente sobre o maior mico do dia", "o outro chega indignado com algo que leu no grupo hoje",
            "o outro faz uma pergunta absurda tirada de algo que aconteceu hoje", "o outro lê o maior mico do dia como boletim de ocorrência",
            "os dois discutem em duas falas quem foi o maior vacilão do dia")
ENDINGS = ("com um conselho idiota tirado de uma história de hoje", "com uma aposta entre os dois sobre quem vai dar vexame amanhã",
           "com um agradecimento falso a quem mais passou vergonha hoje", "com um dos dois indo embora por causa de algo que rolou hoje",
           "com um recado para um personagem do dia", "com a brincadeira que voltou no episódio, virada do avesso")
HELLOS = ("Chega mais, cambada do {g}!", "Senta que lá vem treta, {g}!", "Boa, tropa do {g}!", "Acorda, {g}!", "Abre o olho, povo do {g}!",
          "Larga esse teclado e escuta, {g}!", "Cheguei, bando de sem futuro do {g}!", "Segura essa, {g}!")


def _worn(recent: list[str]) -> list[str]:
    """Falas de abertura, despedida e virada de quadro dos últimos episódios, que não podem voltar."""
    out = []
    for r in recent:
        lines = [_line_only(x) for x in r.splitlines() if x.strip()]
        out += lines[:1] + [x for x in lines[1:-2] if re.search(r"(?i)frase do dia|rodada rel[âa]mpago|momento solene", x)] + lines[-2:]
    return list(dict.fromkeys(x[:160] for x in out))


def _hello(script, recent: list[str], group: str):
    """Garantia no código: a primeira fala cumprimenta o grupo, e não começa igual a um episódio recente nem com o bordão gasto."""
    start = lambda t: " ".join(_words(_line_only(t))[:2])
    used = {start(r.splitlines()[0]) for r in recent if r.strip()}
    text = script[0].text
    first, *rest = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
    greets = momentos._bare(group).lower() in momentos._bare(text).lower()
    worn = bool(re.search(r"(?i)\bviciad[oa]s\b", first)) or (greets and start(text) in used)
    if greets and not worn:
        return script
    hello = random.choice([h for h in (x.format(g=group) for x in HELLOS) if start(h) not in used] or [HELLOS[0].format(g=group)])
    keep = " ".join(rest) if worn else text  # entrou contando história sem dar oi: a história fica, o oi vem antes
    script[0].text = " ".join(x for x in (hello, "" if greets else "Começando o podcast de hoje.", keep) if x)
    return script


def write(transcript: str, s, group: str, stats: dict, names: list[str] | None, words: int, sfx, recent: list[str] | None,
          liked: list[str] | None, weekly: dict | None = None, strict: bool = False,
          picks: list[str] | None = None, wanted: list[str] | None = None, hour: int = 19, memory: list[str] | None = None,
          about: str = "", pagode: str = "", real: list[dict] | None = None, heard: str = "", last_prize: str = ""):
    """Roteiro completo de zoeira. `strict` (geração manual): ou a IA principal faz o humor, ou para com SemHumor.
    `picks`: histórias que o dono marcou no painel. `wanted`: pedaços de frase que ele escreveu, procurados na conversa."""
    from . import script_writer as sw

    words = LIMIT - 10 if int(stats.get("total") or 0) >= s.busy_messages else min(words, LIMIT - 10)  # dia cheio usa o espaço todo
    facts, people = sw.build_facts(stats, s.top_title), ", ".join(names or []) or "(veja a transcrição)"
    long = len(transcript) > SHORT
    found = momentos.find(transcript, limit=30) if long else []
    about = f"QUEM É QUEM (escrito pelo dono do grupo, é verdade):\n{about}\n\n" if about else ""
    t0 = time.time()

    def until(seconds: float):  # a mesma configuração, com hora para acabar (contada do começo do roteiro)
        return dataclasses.replace(s, deadline=t0 + seconds)

    items = agenda(transcript, until(150), about) if long else []
    top, gems = _must(items), pearls(items)
    if items:
        shown = sorted(items, key=lambda x: -x["nota"])[:60]
        day = ("(Abaixo está TUDO que aconteceu no período, em ordem, com as falas reais. Os números estão em DADOS.)\n"
               + "\n".join(_line(x) for x in items if x in shown))
    else:
        day = transcript[-60_000:]
    chosen = list(picks or []) + [m.text for m in momentos.locate(transcript, [{"fala": w, "nota": 10} for w in wanted or []])]
    if chosen:
        agenda_txt = "\n\n".join(chosen)
        must = "PAUTA OBRIGATÓRIA (escolhida pelo dono do grupo, entra tudo, com contexto):\n" + agenda_txt + "\n\n"
    else:
        rolo = saga(items)
        must = ("PAUTA DO EPISÓDIO\n"
                + ("O ROLO DAS GUILDS E AS BRIGAS DO DIA, em ordem (obrigatório: é a maior história do episódio, costurada do começo ao fim, com a sua opinião):\n" + "\n".join(_line(x) for x in rolo) + "\n\n" if rolo else "")
                + "HISTÓRIAS (conte as 3 que rendem mais risada):\n" + "\n".join(_line(x) for x in [x for x in top if x not in rolo][:6])
                + "\n\nPÉROLAS (conte 5 ou 6, as que fazem rir sozinhas, com a situação antes):\n"
                + "\n".join(f"- {f} (contexto: {x['contexto'][:160]})" for x, f in gems[:9]) + "\n\n") if top else ""
    if real:
        must += ("ÁUDIO REAL (a voz da própria pessoa toca no episódio, é o que mais faz rir). Para CADA um: uma fala conta a situação e TERMINA chamando o áudio, "
                 "tipo \"aí o Fulano mandou essa:\", com o nome dele e o campo \"sfx\" igual ao código. NÃO diga nem adiante o que ele fala. A fala seguinte, do outro, reage ao que foi dito.\n"
                 + "\n".join(f"- {c['sfx']}: {c['who']} diz \"{c['fala']}\"" for c in real) + "\n\n")
    if heard:
        must += "O QUE O GRUPO ACHOU DOS ÚLTIMOS EPISÓDIOS (faça mais do tipo de coisa que fez rir e menos do que reclamaram; os assuntos têm que ser novos):\n" + heard + "\n\n"
    worn = _worn(recent or [])
    must += (f"ABERTURA DE HOJE: a primeira fala SEMPRE cumprimenta a galera pelo nome do grupo e diz que está começando o podcast do dia, com palavras novas; ninguém começa a contar história antes disso. Depois, {random.choice(OPENINGS)}. DESPEDIDA DE HOJE: {random.choice(ENDINGS)}. Isto vale mais que a abertura e a despedida "
             "fixas pedidas em outro lugar. Nunca chame ninguém de \"viciado\" nem a galera de \"viciados\", nem comece com \"Salve\".\n")
    if worn:
        must += ("FALAS GASTAS (já usadas, a galera enjoou: não repita estas frases, nem o jeito de abrir, de chamar a frase do dia, de abrir a rodada e de se despedir):\n"
                 + "\n".join(f"- {x}" for x in worn[:24]) + "\n")
    must += "\n"
    busy = int(stats.get("total") or 0) >= s.busy_messages
    head, tail = sw.PROMPT.format(
        a=s.host_a, b=s.host_b, podcast=s.podcast_name, words=words, size_rule=SIZE_BUSY if busy else SIZE_CALM,
        depth_rule=DEPTH_BUSY if busy else DEPTH_CALM, transcript="@@DIA@@", people=people, group=group, greeting=sw.greeting_for(hour),
        top_title=s.top_title, sign_off=s.sign_off, facts=facts, weekly_block=sw.build_weekly(weekly), memory_block="",
        tone_block=TONE, sfx_rule=sw.sfx_rule(sfx), summary_block=sw.SUMMARY_BLOCK if s.text_summary else "",
        summary_schema=',"summary":"..."' if s.text_summary else "").split("@@DIA@@")
    head += about + must
    prompt = head + day + tail
    laughs = ("\n\nONDE A GALERA MAIS RIU (conversa original, boa fonte de falas reais):\n" + momentos.material(found[:14])) if found else ""
    past = (liked or [])[:2]  # só o que o dono marcou como bom: o último episódio pode ter sido ruim
    script, model, why, lost = None, "", "", ""
    # no automático, a IA reserva é o último recurso; na mão, sem a principal não grava
    # hora para acabar cada tentativa: o episódio nunca passa de uns 9 minutos nesta etapa
    for main_only, wait, stop in [(True, 0, 330)] + [(True, w, 450) for w in WAITS] + ([] if strict else [(False, 0, 560)]):
        if wait and "demora" not in why:
            time.sleep(wait)
        try:
            if why:  # segunda tentativa mais leve: só a pauta, sem o resto do dia (demora menos e gasta menos cota)
                laughs, day = "", (day if not items else "\n".join(_line(x) for x in items if x in top))
                prompt = head + day + tail
            draft = script or sw._parse(sw._generate(until(stop - 60), prompt, json_mode=True, temperature=0.95, timeout_s=90), s)
            script = draft
            payload = {"turns": [{"speaker": t.speaker, "style": t.style, "transition": t.transition, "sfx": t.sfx, "text": t.text}
                                 for t in draft], "memory": draft.memory, **({"summary": draft.summary} if draft.summary else {})}
            sw._used.model = ""
            funny = sw._parse(sw._generate(until(stop), PUNCH.format(
                a=s.host_a, b=s.host_b, words=words, sfx_rule=sw.sfx_rule(sfx), group=group, people=people, facts=facts, about=about, chosen=must,
                material=("O DIA INTEIRO:\n" if items else "TRANSCRIÇÃO (consulta):\n") + day + laughs,
                past=PAST.format(past="\n---\n".join(past)) if past else "", script=json.dumps(payload, ensure_ascii=False),
                summary_note=' e "summary"' if draft.summary else ""), json_mode=True, temperature=1.0, timeout_s=130, main_only=main_only), s)
            if len(funny) < max(6, len(draft) // 2) <= len(draft):
                raise RuntimeError(f"o retoque devolveu só {len(funny)} falas")
            funny.memory, funny.summary = funny.memory or draft.memory, funny.summary or draft.summary
            script, model, why = funny, getattr(sw._used, "model", ""), ""
            lost = getattr(sw._used, "why", "")
            break
        except Exception as e:  # noqa: BLE001
            why = f"[{_cause(e)}] {type(e).__name__}: {e}"[:260]
            log.warning("roteiro de zoeira falhou: [%s] %s: %s", _cause(e), type(e).__name__, str(e)[:900])
    if why or script is None:
        raise sw.SemHumor(f"humor falhou, parei antes de gravar: {why}")
    if items and not chosen:
        script = sew(script, saga(items), dataclasses.replace(s, deadline=time.time() + 110), about)
    script = _no_ranking(script)
    source = transcript if len(transcript) <= 240_000 else day + laughs
    if not chosen:  # cobra só o que ficou de fora de verdade, olhando além da pauta obrigatória
        agenda_txt = "\n".join(_line(x) for x in left_out([*saga(items), *[x for x in top if x not in saga(items)][:3]], script)[:6])
    script = trim(sw.fix_total(review(script, source, dataclasses.replace(s, deadline=time.time() + 100), facts, agenda_txt, about), stats))
    if sw.count_words(script) > LIMIT + 15:
        script = sw.fit_length(script, dataclasses.replace(s, deadline=time.time() + 45), words)
    _call_clips(script, real or [], s)
    script = sw.limit_sfx(sw.polish(sw.fix_names(script, names or [], transcript)), sfx)
    script = _fresh_end(_hello(script, recent or [], group), recent or [], group)
    script = homenagem(script, dataclasses.replace(s, deadline=time.time() + 100), about, pagode, last_prize, "\n".join(_line(x) for x in items if x in top or x in saga(items))[:9000], _stars(items))
    script.model, script.punched, script.warn = model, True, ""
    script.moments = [{"when": x["when"], "who": x["who"], "text": "\n".join([f"{x['titulo'] or x['tipo'].capitalize()}: {x['contexto']}", *x["falas"]])}
                      for x in sorted(items, key=lambda x: -x["nota"])[:40]] or [{"when": m.when, "who": m.who, "text": m.text} for m in found]
    if model and model != s.text_model:
        script.warn = ("A cota da IA principal acabou ou ela estava lotada: a IA reserva escreveu este, e costuma sair menos engraçado."
                       if "lite" in model else f"Escrito pela segunda IA ({model}), porque a principal não respondeu. Motivo: {lost or 'desconhecido'}")
    return script
