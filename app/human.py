"""Traduz erro técnico para uma frase que o dono do podcast entende, dizendo o que fazer."""

_RULES = [
    (("placar",), ""),  # observação interna do roteiro, não é problema para o dono
    (("humor falhou",), "A IA não conseguiu escrever as piadas (cota grátis cheia ou Gemini lotado). Parei antes de gravar, para não gastar voz com episódio sem graça. Tente mais tarde."),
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
    low = err.lower()
    for keys, text in _RULES:
        if any(k in low for k in keys):
            return "" if sent and "desconectado" in text else text
    return err if len(err) < 120 and "{" not in err and "http" not in low else "Algo deu errado. Tente criar de novo."
