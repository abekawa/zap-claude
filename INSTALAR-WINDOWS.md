# INSTALAR-WINDOWS.md — roteiro para o Claude seguir num PC com Windows

Você está lendo isto porque o dono deste computador pediu que você instale o leitor de WhatsApp. Ele não é
programador. Explique cada passo em uma frase simples antes de rodar. Só pergunte quando for necessário.

No Windows não há banco local legível do WhatsApp, então usamos o `gateway.js`: um programa pequeno (Node + Baileys)
que se conecta ao WhatsApp do dono como "dispositivo vinculado", igual ao WhatsApp Web, e grava as mensagens em
`messages.jsonl`. É **só leitura**: o código não tem função de envio, não marca como lida, não aparece "online".
O `zap.py` lê esse arquivo.

Regras durante tudo: não altere os arquivos do kit; nunca envie nada pelo WhatsApp; não guarde conteúdo de
conversas em arquivos, notas ou memória; nunca mostre chaves de API no chat. Se algo falhar, veja `SOCORRO.md`.

Os comandos abaixo são para o terminal do Claude Code no Windows (Git Bash). Se o seu terminal for PowerShell,
`~` também funciona; onde houver diferença, está indicado.

## Passo 1 — Checar o que já existe

```bash
node -v; npm -v; git --version; python --version
```

O que faltar, instale com o winget (vem com o Windows 10/11) e **avise o dono que pode aparecer uma janela de
permissão do Windows para ele clicar em Sim**:

```bash
winget install -e --id OpenJS.NodeJS.LTS
winget install -e --id Git.Git
winget install -e --id Python.Python.3.12
```

Depois de instalar algo, o terminal atual ainda não enxerga o programa novo. Rode os comandos seguintes num
terminal novo, ou peça ao dono para fechar e abrir o Claude de novo e cole este roteiro outra vez (diga que é
rápido e que vai continuar de onde parou).

## Passo 2 — Preparar o gateway

```bash
cd ~/zap-claude && npm install --no-audit --no-fund && python -m py_compile zap.py && echo "kit OK"
```

## Passo 3 — Parear com o celular (uma vez)

Rode o gateway em segundo plano e acompanhe o log:

```bash
cd ~/zap-claude && (node gateway.js > gateway.out 2>&1 &) ; sleep 8; tail -n 5 gateway.log
```

Em poucos segundos ele salva `qr.png` e abre a imagem na tela. Peça ao dono: no celular, WhatsApp → três pontos
(Android) ou Configurações (iPhone) → **Dispositivos conectados** → **Conectar dispositivo** → apontar a câmera para
o QR na tela. Se a imagem não abriu, rode `start qr.png` (Git Bash: `cmd //c start qr.png`). O QR muda a cada
~20 s; a imagem é regravada, basta reabrir.

Espere e confira:

```bash
sleep 20; tail -n 5 ~/zap-claude/gateway.log
```

Quando aparecer `CONECTADO como <número>`, está pareado. Logo em seguida vêm linhas `histórico: N recebidas`: é
o celular mandando as conversas antigas. Pode levar alguns minutos; continue os passos enquanto isso.

```bash
python ~/zap-claude/zap.py doctor
python ~/zap-claude/zap.py chats -n 10
```

Mostre as 10 conversas em lista simples (hora da última mensagem, nome).

## Passo 4 — Deixar o gateway ligando sozinho com o Windows

O gateway precisa ficar rodando para gravar o que chega. Copie o iniciador para a pasta Inicializar:

```bash
cp ~/zap-claude/autostart-windows.vbs "$APPDATA/Microsoft/Windows/Start Menu/Programs/Startup/zap-claude.vbs" && echo "autostart OK"
```

(PowerShell: `Copy-Item ~/zap-claude/autostart-windows.vbs "$env:APPDATA/Microsoft/Windows/Start Menu/Programs/Startup/zap-claude.vbs"`)

Explique ao dono: a partir do próximo login o gateway sobe escondido, sem janela. Só pode haver **um** gateway
rodando por vez; o que você iniciou no passo 3 continua valendo até o PC reiniciar.

## Passo 5 — Transcrição de áudio

Pergunte ao dono qual das três ele quer. Se ele não souber, explique em uma frase cada:

- **OpenAI**: precisa de chave (platform.openai.com → API keys); custa centavos por minuto de áudio; melhor qualidade.
- **Gemini**: precisa de chave do Google AI Studio; tem faixa grátis.
- **Local**: sem conta nenhuma, o áudio não sai do PC; um comando instala; um pouco mais lento.

### 5a. Chave (OpenAI ou Gemini)

Crie o arquivo com um espaço para a chave e abra no Bloco de Notas para o dono colar (a chave não passa pelo chat):

```bash
printf '{\n  "openai_api_key": "COLE-AQUI-A-CHAVE-DA-OPENAI",\n  "gemini_api_key": ""\n}\n' > ~/zap-claude/config.json && notepad ~/zap-claude/config.json
```

Explique: a chave da OpenAI começa com `sk-`. Se for Gemini, ela vai em `gemini_api_key` e o campo da OpenAI fica `""`.
O dono cola, salva (Ctrl+S), fecha e avisa. Então `python ~/zap-claude/zap.py doctor` deve mostrar
`transcrição de áudio: openai` (ou gemini). Nunca imprima o `config.json`.

### 5b. Local (faster-whisper)

```bash
python ~/zap-claude/zap.py local
```

Instala o `uv`, cria `.venv`, instala o faster-whisper e baixa o modelo `small` (~485 MB). De 2 a 5 minutos.
Depois `python ~/zap-claude/zap.py doctor` deve mostrar `transcrição de áudio: local`.

### 5c. Nenhuma

Pule. Áudio aparece como `[audio 20s]`.

## Passo 6 — Primeiro uso de verdade

```bash
python ~/zap-claude/zap.py resumo --horas 6
python ~/zap-claude/zap.py ler --horas 6 --transcrever -n 150
```

Responda como se o dono tivesse perguntado "o que me falaram nas últimas 6 horas?": por conversa, o que foi dito,
quem pediu o quê, o que ficou pendente. Áudios recebidos **depois do pareamento** vêm com 🎤; os do histórico
anterior não têm o arquivo (aparece "mídia não disponível"), isso é esperado.

## Passo 7 — Deixar pronto para o dia a dia

1. Acrescente ao final de `~/.claude/CLAUDE.md` (crie se não existir):

```
- WhatsApp deste PC: leitura via `python ~/zap-claude/zap.py` (regras em ~/zap-claude/CLAUDE.md). Só leitura, nunca enviar. O gateway.js precisa estar rodando (zap.py doctor).
```

2. Explique ao dono em 3 frases: abrir o Claude na pasta `~/zap-claude` (ou em qualquer pasta), deixar o PC
ligado, e perguntar em português normal. Dê 3 exemplos de perguntas.

3. Para atualizar o kit no futuro: "atualize o zap-claude" → `git -C ~/zap-claude pull && npm --prefix ~/zap-claude install`.
