"""Rede de segurança: busca na Evolution as mensagens que o aviso (webhook) não entregou."""
import logging

from .textutil import clean_sender, phone_digits

from .webhook import parse_event

log = logging.getLogger("sync")


_people_at: dict[str, float] = {}


def refresh_people(db, evo, group_jid: str, min_interval: int = 3 * 3600, s=None) -> int:
    """Lê os participantes do grupo e guarda: identificador -> telefone (e nome, se vier). Nunca levanta erro.
    No máx. 1 vez a cada 3 h por grupo, para não sobrecarregar o WhatsApp (já deu rate-overlimit antes)."""
    import time as _t
    if _t.time() - _people_at.get(group_jid, 0) < min_interval:
        return 0
    _people_at[group_jid] = _t.time()
    if s is not None:
        learn_from_history(s, db, evo, group_jid)  # primeiro: nomes vistos nas mensagens (o mais confiável)
    try:
        parts = evo.group_participants(group_jid)
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui ler os participantes do grupo: %s", e)
        return 0
    try:  # todos os contatos de uma vez: identificador (lid ou telefone) -> nome de perfil
        for c in evo.all_contacts():
            nm = clean_sender(c.get("pushName") or "")
            rid = str(c.get("remoteJid") or c.get("id") or "")
            if nm and rid:
                d = rid.split("@")[0]
                if not db.get_person(d):
                    db.set_person(d, nm)
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui ler os contatos: %s", e)
    n = 0
    for x in parts:
        lid = phone = ""
        for v in x.values():
            if not isinstance(v, str):
                continue
            if v.endswith("@lid"):
                lid = v.split("@")[0]
            elif v.endswith("@s.whatsapp.net"):
                phone = v.split("@")[0]
        name = (x.get("name") or x.get("notify") or x.get("pushName") or "").strip()
        for key in {lid, phone} - {""}:
            if phone:
                db.set_person("tel:" + key, phone)
            if name and not db.get_person(key):
                db.set_person(key, name)
        n += 1
    return n


def learn_names(db, msgs) -> int:
    """Guarda identificador -> nome de perfil de todas as mensagens que trazem o nome (e o telefone, se vier)."""
    n = 0
    for m in msgs:
        if m.pid and m.phone:
            db.set_person("tel:" + m.pid, m.phone)
        if m.pid and m.push and not db.get_person(m.pid):
            db.set_person(m.pid, m.push)
            n += 1
        if m.phone and m.push and not db.get_person(m.phone):
            db.set_person(m.phone, m.push)
    return n


def learn_from_history(s, db, evo, group_jid: str) -> int:
    """Lê o histórico recente do grupo na Evolution só para aprender nomes de quem já falou. Nunca levanta erro."""
    try:
        recs = evo.find_messages(group_jid, 0, max_pages=40)
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui ler o histórico para aprender nomes: %s", e)
        return 0
    return learn_names(db, parse_event({"event": "messages.upsert", "data": recs}, s.owner_name))


def is_id(name: str) -> bool:
    return bool(phone_digits(name))


contact_lookup = None  # função (identificador, telefone) -> nome salvo na agenda; o main liga na conexão reserva
_contact_at: dict[str, float] = {}


def saved_contact(db, pid: str, phone: str) -> str:
    """Contato salvo na agenda. Guarda o que achou; quando não acha, só pergunta de novo depois de 6 h."""
    import time as _t
    known = db.get_person("contact:" + pid)
    if known or contact_lookup is None or _t.time() - _contact_at.get(pid, 0) < 6 * 3600:
        return known
    _contact_at[pid] = _t.time()
    try:
        known = contact_lookup(pid, phone)
    except Exception as e:  # noqa: BLE001
        log.warning("não consegui ler o contato salvo: %s", e)
        return ""
    if known:
        db.set_person("contact:" + pid, known)
    return known


def learn_and_resolve(db, evo, m) -> str:
    """Nome para mostrar: o do perfil (e guarda), senão o já conhecido, senão o que a Evolution sabe."""
    if m.pid and m.tag:
        db.set_person(f"tag:{m.group_jid}:{m.pid}", m.tag)  # a etiqueta vale só no grupo dela
    if m.pid and m.phone:
        db.set_person("tel:" + m.pid, m.phone)  # telefone real, para usar só se não houver nome
    if m.push:
        if m.pid:
            db.set_person(m.pid, m.push)
        if m.phone:  # assim o mesmo contato tem nome também quando aparece só pelo telefone
            db.set_person(m.phone, m.push)
        return m.push
    if m.pid and is_id(m.sender):
        known = db.get_person(m.pid)
        if not known and evo is not None:
            try:
                known = clean_sender(evo.contact_name(m.pid, db.get_person("tel:" + m.pid)))
            except Exception:  # noqa: BLE001
                known = ""
            if known:
                db.set_person(m.pid, known)
        return known or m.sender
    return m.sender


def backfill(s, db, evo, g: dict, since_ts: int) -> int:
    """Guarda as mensagens do grupo desde `since_ts` que ainda não estão no banco. Nunca levanta erro."""
    refresh_people(db, evo, g["jid"], s=s)
    try:
        recs = evo.find_messages(g["jid"], since_ts)
    except Exception as e:  # noqa: BLE001
        log.warning("%s: não consegui buscar o histórico na Evolution: %s", g.get("name"), e)
        return 0
    msgs = parse_event({"event": "messages.upsert", "data": recs}, s.owner_name)
    learn_names(db, msgs)  # 1ª passada: aprende quem é quem (a mesma pessoa pode ter o nome em outra mensagem)
    added = 0
    for m in msgs:
        if m.group_jid != g["jid"] or m.ts < since_ts:
            continue
        if db.count_message(m.msg_id):
            continue
        db.add_message(m.msg_id, m.group_jid, learn_and_resolve(db, evo, m), m.text, m.ts, "" if m.from_me else m.pid)
        added += 1
    if added:
        log.info("%s: recuperei %d mensagens que o webhook não entregou", g.get("name"), added)
    return added
