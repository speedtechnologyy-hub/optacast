# OptaCast

Todo dia às 19:00 lê as conversas de um grupo do WhatsApp, a IA escreve uma conversa entre dois apresentadores, gera a voz e posta o áudio no grupo. Tudo com ferramentas grátis.

```
Evolution API --webhook--> este app (guarda msgs) --19:00--> Gemini (roteiro) --> Gemini TTS (voz) --> Evolution API (posta no grupo)
```

## Instalar na VPS

1. **Evolution:** crie uma instância nova (ex.: `podcast`) e conecte o número do bot (QR code). Não use a mesma instância de outros projetos.
2. **Chave do Gemini:** pegue grátis em aistudio.google.com.
3. Na VPS:
   ```
   git clone https://github.com/speedtechnologyy-hub/optacast && cd optacast
   cp .env.example .env
   nano .env        # preencha EVOLUTION_*, GEMINI_API_KEY e WEBHOOK_SECRET
   docker compose up -d --build
   ```
4. **Webhook:** na instância da Evolution, ative o webhook com o evento `MESSAGES_UPSERT` apontando para
   `http://IP_DA_VPS:8000/webhook/SEU_WEBHOOK_SECRET`
   (se a Evolution roda em Docker na mesma VPS e não alcançar o IP, use `http://host.docker.internal:8000/...` ou `http://172.17.0.1:8000/...`).
5. **Escolher o grupo:** ponha o bot no grupo e abra no navegador
   `http://IP_DA_VPS:8000/groups/SEU_WEBHOOK_SECRET`
   Copie o `jid` do grupo para `GROUP_JID` no `.env` (ou escreva o nome exato em `GROUP_NAME`) e rode `docker compose up -d`.

O bot só guarda mensagens a partir do momento em que `GROUP_JID` está definido e só do grupo escolhido. Elas ficam 7 dias.

## Testar sem postar

```
curl -X POST "http://IP_DA_VPS:8000/run/SEU_WEBHOOK_SECRET"
```
Gera o episódio em `data/episodes/AAAA-MM-DD/` (`episodio.ogg`, `episodio.mp3` e `roteiro.json`) e **não** manda no grupo. Para mandar de verdade na hora: `?dry=false`.

## Ajustes úteis

- **Vozes:** mude `HOST_*_VOICE` no `.env` (vozes do Gemini: Puck, Kore, Charon, Zephyr, Achird, Sulafat…).
- **Vinheta:** coloque `intro.mp3` e/ou `outro.mp3` na pasta `assets/` e rode `docker compose up -d --build`.
- **Menos de 5 mensagens no dia:** não gera episódio (`MIN_MESSAGES`).
- **Cota grátis do Gemini TTS é pequena.** Se acabar, o app troca sozinho para a voz grátis do Edge TTS no episódio inteiro.

## Cuidados

- Use um chip/instância só do bot. A Evolution não é a API oficial do WhatsApp e o número pode ser bloqueado.
- Avise o grupo de que um resumo diário é gerado.
- Não deixe a porta 8000 aberta para todo mundo sem necessidade: a senha do webhook protege as rotas, mas feche no firewall o que não for usar.
