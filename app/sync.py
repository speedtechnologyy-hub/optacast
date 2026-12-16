"""Rede de segurança: busca na Evolution as mensagens que o aviso (webhook) não entregou."""
import logging

from .webhook import parse_event

log = logging.getLogger("sync")


def is_id(name: str) -> bool:
    d = name.replace("+", "").replace(" ", "")
    return d.isdigit() and len(d) >= 8


def learn_and_resolve(db, evo, m) -> str:
    """Nome para mostrar: o do perfil (e guarda), senão o já conhecido, senão o que a Evolution sabe."""
    if m.pid and m.phone:
        db.set_person("tel:" + m.pid, m.phone)  # telefone real, para usar só se não houver nome
    if m.push:
        if m.pid:
            db.set_person(m.pid, m.push)
        return m.push
    if m.pid and is_id(m.sender):
        known = db.get_person(m.pid)
        if not known and evo is not None:
            try:
                known = evo.contact_name(m.pid)
            except Exception:  # noqa: BLE001
                known = ""
            if known:
                db.set_person(m.pid, known)
        return known or m.sender
    return m.sender


def backfill(s, db, evo, g: dict, since_ts: int) -> int:
    """Guarda as mensagens do grupo desde `since_ts` que ainda não estão no banco. Nunca levanta erro."""
    try:
        recs = evo.find_messages(g["jid"], since_ts)
    except Exception as e:  # noqa: BLE001
        log.warning("%s: não consegui buscar o histórico na Evolution: %s", g.get("name"), e)
        return 0
    added = 0
    for m in parse_event({"event": "messages.upsert", "data": recs}, s.owner_name):
        if m.group_jid != g["jid"] or m.ts < since_ts:
            continue
        if db.count_message(m.msg_id):
            continue
        db.add_message(m.msg_id, m.group_jid, learn_and_resolve(db, evo, m), m.text, m.ts)
        added += 1
    if added:
        log.info("%s: recuperei %d mensagens que o webhook não entregou", g.get("name"), added)
    return added
