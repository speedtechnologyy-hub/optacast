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
- Música de fundo própria: no **Dashboard**, em "Música de fundo", envie um MP3 (de uma biblioteca livre, como Pixabay Music ou YouTube Audio Library; confira a licença). O volume é nivelado sozinho e "Voltar ao padrão" restaura a música gerada pelo sistema.
- Nome falado do grupo: em Grupos → Configurar, "Como chamar o grupo no podcast".
- Vinheta e música de fundo: já vêm prontas (geradas por código). Para usar as suas, coloque `intro.mp3`, `outro.mp3` e/ou `fundo.mp3` na pasta `assets/` e atualize. `BG_MUSIC=0` desliga o fundo e `BG_VOLUME` ajusta o volume.
- Os episódios ficam 14 dias no histórico (`EPISODE_RETENTION_DAYS`).

## Mais de um WhatsApp

Na aba **WhatsApp** do painel, "Adicionar outro número" cria uma instância nova na Evolution (só a nova, as existentes não são mexidas), liga o webhook e mostra o QR code. Em **Grupos**, cada grupo fica ligado ao número que o listou, e o painel tem uma troca de número no topo do menu: Dashboard, Grupos e Histórico mostram só o número escolhido. Um mesmo grupo só pode ser ligado por um número. `INTERNAL_URL` (padrão `http://optacast:8000`) é o endereço que a Evolution usa para chamar o OptaCast.

## Controles por grupo

Em **Grupos → Configurar**: tom do episódio (zoeira, sério, informativo), dias da semana sem episódio, "Pausar hoje" e a opção de mandar um **resumo em texto** junto com o áudio.
Em dias muito movimentados (acima de `MAP_THRESHOLD` caracteres, padrão 30000) o dia é resumido em blocos antes de montar o episódio, para não ficar superficial.

## Recursos do episódio

- **Placar e prêmios:** total de mensagens, "Mestre da Escrita" (`TOP_TITLE`) e prêmios extras (Rei dos Áudios, Romancista, Coruja) calculados em código.
- **Áudios e imagens:** o Gemini transcreve os áudios e descreve as imagens do grupo (`MEDIA_AI=0` desliga; `MEDIA_MAX_PER_DAY` limita por dia). Áudios com mais de 4 minutos são ignorados.
- **Memória:** depois de cada episódio **enviado**, ficam guardadas as piadas e assuntos para os próximos fazerem referência.
- **Resumão da semana:** no dia `WEEKLY_DAY` (0=segunda ... 6=domingo, padrão domingo) o episódio inclui um bloco com a semana.
- **Efeitos de transição** nas trocas de assunto e volume padronizado (-16 LUFS).

## Confiabilidade

- Se o episódio automático falhar, tenta de novo até 3 vezes (a cada 10 minutos). Se o áudio já foi gerado e só o envio falhou, refaz só o envio.
- Se esgotar as tentativas, o bot avisa você no WhatsApp (`ALERT_NUMBER`, só números com DDI, ex.: 5511999999999; vazio = o próprio número do bot).
- Backup diário do banco em `data/backups/` (guarda os 7 últimos).

## Links e feed

- Em **Histórico**, "Copiar link" gera uma página pública com o player do episódio (só abre para quem tem o link).
- Em **Grupos → Configurar**, "Feed RSS privado" gera um endereço para adicionar em apps de podcast (Pocket Casts, AntennaPod etc.). Não compartilhe, quem tem o link ouve os episódios.
- Se os links saírem com o endereço errado, defina `PUBLIC_URL=https://cast.optapay.cloud` no `.env`.

## Cuidados

- Use um número/instância só do bot. A Evolution não é a API oficial do WhatsApp e o número pode ser bloqueado.
- Avise o grupo de que um resumo diário é gerado.
- A porta 8000 só abre dentro da própria VPS; o acesso de fora é pelo HTTPS do Caddy.
