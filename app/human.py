"""Traduz erro técnico para uma frase que o dono do podcast entende, dizendo o que fazer."""

import re

_RULES = [
    (("placar",), ""),  # observação interna do roteiro, não é problema para o dono
    (("humor falhou, parei antes de gravar: [chave]",), "O Google recusou a chave do Gemini. Confira em Ajustes, Sistema, se ela foi colada inteira e está ativa."),
    (("humor falhou, parei antes de gravar: [cota-dia]",), "A cota grátis do dia acabou nas suas chaves. Chave nova da mesma conta ou do mesmo projeto divide a mesma cota. Volta amanhã de madrugada."),
    (("humor falhou, parei antes de gravar: [cota",), "O Google disse que a cota grátis acabou agora. Espere uns minutos e tente de novo; se repetir, só amanhã."),
    (("humor falhou, parei antes de gravar: [lotada]",), "A IA do Google está lotada agora. Não é a sua chave. Tente de novo em 10 ou 15 minutos."),
    (("humor falhou, parei antes de gravar: [demora]",), "A IA do Google demorou demais para responder. Não é a sua chave. Tente de novo."),
    (("humor falhou, parei antes de gravar: [bloqueio]",), "O Google barrou o texto (conteúdo pesado demais para a IA dele). Não é a chave nem a cota. Em Escolher histórias, tire a mais pesada e gere de novo."),
    (("humor falhou",), "A IA respondeu com erro ao escrever as piadas, e não foi a cota. Parei antes de gravar."),
    (("ia reserva escreveu",), "A cota da IA principal acabou ou ela estava lotada. A IA reserva escreveu este, e costuma sair menos engraçado."),
    (("retoque de humor não rodou",), "O retoque de humor não rodou neste episódio. Se ficou sem graça, crie de novo."),
    (("limit: 10 requests per day", "exceeded for model", "usei a reserva"),
     "A cota grátis da voz do Gemini acabou por hoje, então saiu com a voz reserva."),
    (("429", "resource_exhausted", "rate limit", "quota"),
     "A cota grátis do Gemini acabou por hoje. Ela volta amanhã."),
    (("falha ao enviar", "connection closed", "não consegui enviar"),
     "O áudio ficou pronto, mas o WhatsApp estava desconectado na hora. Com ele conectado, toque em Enviar ao grupo."),
    (("not_found", "is not found for api version"), "O modelo de IA configurado não existe mais no Gemini."),
    (("reiniciou antes", "travou ou foi interrompido"), "Foi interrompido no meio (o sistema reiniciou). Crie de novo."),
    (("nenhuma mensagem",), "Não havia mensagens guardadas nesse período."),
    (("503", "unavailable", "overloaded", "timeout", "timed out"),
     "O Gemini estava sobrecarregado. Tente de novo em alguns minutos."),
]


def explain(err: str, sent: bool = False) -> str:
    if not err:
        return ""
    m = re.search(r"O pagode não saiu cantado.*", err)
    if m:  # o motivo do pagode aparece inteiro, sem a tradução do resto esconder
        rest = explain(err.replace(m[0], "").strip(), sent)
        return (m[0][:420] + (" " + rest if rest else "")).strip()
    low = err.lower()
    for keys, text in _RULES:
        if any(k in low for k in keys):
            return "" if sent and "desconectado" in text else text
    return err if len(err) < 120 and "{" not in err and "http" not in low else "Algo deu errado. Tente criar de novo."
