"""Rede de segurança: busca na Evolution as mensagens que o aviso (webhook) não entregou."""
import logging

from .webhook import parse_event

log = logging.getLogger("sync")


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
        db.add_message(m.msg_id, m.group_jid, m.sender, m.text, m.ts)
        added += 1
    if added:
        log.info("%s: recuperei %d mensagens que o webhook não entregou", g.get("name"), added)
    return added
