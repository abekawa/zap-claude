# INSTALAR.md — roteiro para o Claude seguir

Você está lendo isto porque o dono deste Mac pediu que você instale o leitor de WhatsApp. Ele não é programador.
Explique cada passo em uma frase simples antes de rodar. Só pergunte quando for necessário. Siga na ordem.

Regras durante tudo: não altere `zap.py` nem `CLAUDE.md`; nunca envie nada pelo WhatsApp nem instale algo que
envie; não guarde conteúdo de conversas em arquivos, notas ou memória; nunca mostre chaves de API no chat.
Se algo falhar, abra `SOCORRO.md`, ache o caso e siga o que diz lá.

## Passo 0 — Qual sistema?

Se este computador for **Windows**, pare aqui e siga `INSTALAR-WINDOWS.md`. Se for **Mac**, continue.
(Mac com macOS anterior a 12.1, que não roda o WhatsApp Desktop, também segue o `INSTALAR-WINDOWS.md`: o gateway
roda igual no Mac, com `python3` no lugar de `python` e sem o passo do autostart.)

## Passo 1 — Checar o que já existe

```bash
sw_vers -productVersion
ls /Applications/WhatsApp.app >/dev/null 2>&1 && echo "WhatsApp Desktop: instalado" || echo "WhatsApp Desktop: NÃO instalado"
pgrep -x WhatsApp >/dev/null && echo "WhatsApp Desktop: aberto" || echo "WhatsApp Desktop: fechado"
ls ~/Library/Group\ Containers/group.net.whatsapp.WhatsApp.shared/ChatStorage.sqlite >/dev/null 2>&1 && echo "Banco do WhatsApp: encontrado" || echo "Banco do WhatsApp: NÃO encontrado"
python3 --version 2>&1
which ffmpeg >/dev/null && echo "ffmpeg: instalado" || echo "ffmpeg: não instalado (só afeta vídeos; pode seguir)"
```

Diga o resultado em linguagem simples. Depois:

- macOS anterior a 12.1 → o WhatsApp Desktop atual não instala nessa versão. Siga `INSTALAR-WINDOWS.md` (o gateway).
- WhatsApp Desktop não instalado → peça para instalar pela App Store ("WhatsApp Messenger"), abrir e escanear o QR com o celular (WhatsApp → Dispositivos conectados → Conectar dispositivo). Depois continue.
- App instalado mas banco não encontrado → peça para abrir o WhatsApp Desktop e esperar as conversas aparecerem; tente de novo.
- `python3` pediu para instalar "ferramentas de linha de comando" → avise que vai aparecer uma janela do macOS; o dono clica em Instalar; espere terminar.

## Passo 2 — Conferir o kit

```bash
chmod 700 ~/zap-claude && chmod +x ~/zap-claude/zap.py && python3 -m py_compile ~/zap-claude/zap.py && echo "script OK"
python3 ~/zap-claude/zap.py doctor
python3 ~/zap-claude/zap.py chats -n 10
```

Mostre as 10 conversas em lista simples (hora da última mensagem, nome, não lidas). Se der "unable to open" ou
"não consegui ler o banco", veja `SOCORRO.md` → "Acesso ao disco".

## Passo 3 — Transcrição de áudio

Pergunte ao dono qual das três ele quer. Se ele não souber, explique em uma frase cada:

- **OpenAI**: precisa de chave (platform.openai.com → API keys); custa centavos por minuto de áudio; melhor qualidade.
- **Gemini**: precisa de chave do Google AI Studio; tem faixa grátis.
- **Local**: sem conta nenhuma, o áudio não sai do Mac; um comando instala; um pouco mais lento que a nuvem.

### 3a. Chave (OpenAI ou Gemini)

Crie o arquivo com um espaço para a chave e abra no TextEdit para o dono colar (a chave não deve passar pelo chat):

```bash
printf '{\n  "openai_api_key": "COLE-AQUI-A-CHAVE-DA-OPENAI",\n  "gemini_api_key": ""\n}\n' > ~/zap-claude/config.json && chmod 600 ~/zap-claude/config.json && open -e ~/zap-claude/config.json
```

Explique: a chave da OpenAI começa com `sk-`. Se for Gemini, ela vai em `gemini_api_key` e o campo da OpenAI fica `""`.
O dono cola, salva (Cmd+S), fecha o TextEdit e avisa. Então rode `python3 ~/zap-claude/zap.py doctor` e confirme
`transcrição de áudio: openai` (ou gemini). Nunca imprima o `config.json`.

### 3b. Local (faster-whisper, sem conta nenhuma)

Um comando. Ele instala o `uv` (gerenciador de Python) se faltar, cria um ambiente em `~/zap-claude/.venv`,
instala o faster-whisper e baixa o modelo `small` (uns 485 MB). Não usa Homebrew nem precisa de ffmpeg.

```bash
python3 ~/zap-claude/zap.py local
```

Leva de 2 a 5 minutos, conforme a internet. Avise o dono que é normal. Depois:

```bash
python3 ~/zap-claude/zap.py doctor
```

deve mostrar `OK  transcrição local instalada`, `OK  modelo local small` e `transcrição de áudio: local`.
Medido num Mac mini Intel de 2018: um áudio de 20 s leva uns 10 s para virar texto. Mac muito lento →
`python3 ~/zap-claude/zap.py local --modelo base` (mais rápido, um pouco menos preciso). Mais precisão →
`--modelo medium` (1,5 GB, 3 a 4 vezes mais lento).

### 3c. Nenhuma

Pule. Tudo funciona menos áudio, que aparece como `[áudio 20s]`.

## Passo 4 — Primeiro uso de verdade

```bash
python3 ~/zap-claude/zap.py resumo --horas 6
python3 ~/zap-claude/zap.py ler --horas 6 --transcrever -n 150
```

Responda como se o dono tivesse perguntado "o que me falaram nas últimas 6 horas?": por conversa, o que foi dito,
quem pediu o quê, o que ficou pendente. Áudios devem vir com 🎤. Se não vierem, `SOCORRO.md` → "Áudio".

## Passo 5 — Deixar pronto para o dia a dia

1. Acrescente ao final de `~/.claude/CLAUDE.md` (crie se não existir):

```
- WhatsApp deste Mac: leitura via `python3 ~/zap-claude/zap.py` (regras em ~/zap-claude/CLAUDE.md). Só leitura, nunca enviar.
```

2. Explique ao dono em 3 frases: abrir o Claude na pasta `~/zap-claude` (ou em qualquer pasta, por causa da linha
acima), deixar o WhatsApp Desktop aberto, e perguntar em português normal. Dê 3 exemplos de perguntas.

3. Diga que, para atualizar o kit no futuro, basta pedir "atualize o zap-claude" e você roda `git -C ~/zap-claude pull`.
