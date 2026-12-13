# OptaCast

Todo dia, no horário que você escolher, o OptaCast lê as conversas de um grupo do WhatsApp, a IA escreve uma conversa entre dois apresentadores, gera a voz e posta o áudio no grupo. Tem painel web para tudo: conectar o número, escolher os grupos, horários, vozes e ouvir os episódios.

```
Evolution API --webhook--> OptaCast (guarda msgs dos grupos ligados)
OptaCast --no horário--> Gemini (roteiro) --> Gemini TTS (voz) --> Evolution API (posta no grupo)
```

## Instalar na VPS

1. **Evolution:** crie uma instância só para o OptaCast e anote o nome (as letras maiúsculas e minúsculas importam).
2. **Chave do Gemini:** pegue grátis em aistudio.google.com.
3. Na VPS:
   ```
   git clone https://github.com/speedtechnologyy-hub/optacast && cd optacast
   cp .env.example .env
   nano .env
   docker compose up -d --build
   ```
   Preencha `EVOLUTION_URL`, `EVOLUTION_API_KEY`, `EVOLUTION_INSTANCE`, `GEMINI_API_KEY`, `WEBHOOK_SECRET` e `PANEL_PASSWORD` (senhas só com letras e números).
4. **Webhook:** na instância da Evolution, ative o webhook com o evento `MESSAGES_UPSERT` (só esse) e a URL
   `http://optacast:8000/webhook/SEU_WEBHOOK_SECRET`
   (o OptaCast entra na mesma rede Docker da Evolution, por isso o endereço interno `optacast` funciona).
5. **HTTPS do painel (Caddy):** no `Caddyfile` da Evolution, acrescente
   ```
   cast.seudominio.com {
       reverse_proxy optacast:8000
   }
   ```
   e recarregue: `docker exec evolution_caddy caddy reload --config /etc/caddy/Caddyfile`.
   O DNS de `cast.seudominio.com` precisa apontar para a VPS.
6. **Painel:** abra `https://cast.seudominio.com`, entre com o `PANEL_PASSWORD` e siga:
   - **WhatsApp:** gere o QR code e leia com o número do bot.
   - **Grupos:** ligue o podcast nos grupos que quiser e use *Configurar* para horário, nome, vozes e texto de chamada.
   - **Gerar para ouvir (não envia):** confira o resultado em **Histórico** antes de deixar no automático.

## Atualizar

```
cd optacast && git pull && docker compose up -d --build
```
Os dados (mensagens, episódios, configurações) ficam na pasta `data/` e não se perdem.

## Como funciona

- O bot só guarda mensagens dos grupos **ligados** no painel, por 7 dias.
- Se o grupo tiver menos de 5 mensagens no período, não gera episódio nesse dia (`MIN_MESSAGES`).
- O episódio automático cobre desde o último envio até o horário marcado.
- A cota grátis do Gemini TTS é pequena. Se acabar, o episódio inteiro é refeito com a voz grátis do Edge TTS.
- Vinheta: coloque `intro.mp3` e/ou `outro.mp3` na pasta `assets/` e atualize.
- Os episódios ficam 14 dias no histórico (`EPISODE_RETENTION_DAYS`).

## Cuidados

- Use um número/instância só do bot. A Evolution não é a API oficial do WhatsApp e o número pode ser bloqueado.
- Avise o grupo de que um resumo diário é gerado.
- A porta 8000 só abre dentro da própria VPS; o acesso de fora é pelo HTTPS do Caddy.
