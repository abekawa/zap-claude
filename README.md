# zap-claude

Deixa o Claude (app Claude para Mac, aba Code) **ler** o seu WhatsApp. Só leitura: nunca envia nada.

Dois jeitos, escolhidos sozinhos pelo `zap.py`:

- **Mac**: lê o banco local que o **WhatsApp Desktop** (App Store) mantém. Nada a parear, nada rodando.
- **Windows** (ou Mac sem WhatsApp Desktop): o `gateway.js` (Node + Baileys) conecta como dispositivo vinculado,
  igual ao WhatsApp Web, e grava as mensagens em `messages.jsonl`. Só leitura: o código não tem função de envio.

- Texto, fotos, documentos: direto.
- Áudio: transcrito pela OpenAI (Whisper), pelo Gemini, ou **localmente** com faster-whisper (sem conta nenhuma; `python3 zap.py local`).
- Vídeo: fala transcrita e quadros extraídos (ffmpeg).

## Para instalar: cole isto no Claude

Abra o app Claude → **Code** → qualquer pasta → cole (serve para Mac e Windows):

```
Oi. Eu não sou programador. Meu sócio preparou um kit para você ler o meu WhatsApp neste Mac, só em modo leitura. Faça o seguinte:

1. Rode: git clone https://github.com/abekawa/zap-claude.git ~/zap-claude
   (se o git pedir para instalar ferramentas, me avise que vai aparecer uma janela do macOS e eu clico em Instalar; se não der certo, use: mkdir -p ~/zap-claude && curl -L https://github.com/abekawa/zap-claude/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 -C ~/zap-claude)
2. Leia ~/zap-claude/INSTALAR.md e siga até o fim, na ordem, me explicando cada passo em uma frase simples. Só me pergunte algo quando for realmente necessário.

Regras: não altere os arquivos do kit; nunca envie nada pelo WhatsApp; não guarde conteúdo das conversas fora da resposta; não mostre chaves no chat.
```

Depois de instalado, abra o Claude na pasta `~/zap-claude` e pergunte em português: "o que me falaram hoje de manhã?".

## Requisitos

| | Mac | Windows |
|---|---|---|
| Sistema | macOS 12.1+ (exigência do WhatsApp Desktop) | Windows 10/11 |
| WhatsApp | WhatsApp Desktop da App Store, vinculado e **aberto** | nada a instalar; o gateway pareia pelo QR |
| Claude | app Claude com a aba Code (plano Pro ou acima) | idem, mais Git para Windows |
| Node.js | não precisa | LTS (nodejs.org ou winget) |
| Python 3 | o do macOS serve | 3.12 (python.org ou winget) |
| PC ligado | WhatsApp Desktop aberto | gateway rodando (sobe sozinho no login) |

| | |
|---|---|
| Transcrição de áudio | chave OpenAI, chave Gemini, ou `python3 zap.py local` (faster-whisper, sem Homebrew; 20 s de áudio em ~10 s num Intel de 2018) |
| ffmpeg | só para extrair quadros de vídeo (`--frames`) |

## Uso manual

```bash
python3 ~/zap-claude/zap.py doctor                       # checa tudo (no Windows: python em vez de python3)
python3 ~/zap-claude/zap.py chats                        # conversas
python3 ~/zap-claude/zap.py resumo --horas 12            # quem falou comigo
python3 ~/zap-claude/zap.py ler maria --horas 24 --transcrever
python3 ~/zap-claude/zap.py ler --desde 06:00 --ate 12:00 --transcrever --midia
python3 ~/zap-claude/zap.py local                        # instala transcrição local (sem conta)
```

## Arquivos

- `zap.py`: o script (lê o banco do Mac ou o `messages.jsonl`).
- `local_fw.py`: transcrição local (faster-whisper), chamado pelo `zap.py`.
- `gateway.js`, `package.json`, `autostart-windows.vbs`: o gateway Baileys só-leitura (Windows).
- `CLAUDE.md`: regras e exemplos para o Claude quando aberto nesta pasta.
- `INSTALAR.md` (Mac) e `INSTALAR-WINDOWS.md`: roteiros que o Claude segue.
- `SOCORRO.md`: o que fazer quando algo falha.

Atualizar: `git -C ~/zap-claude pull`.

## Privacidade

As conversas ficam no computador. Só o áudio vai para a OpenAI ou Google, se você escolher uma dessas para transcrever;
com a transcrição local nem isso. O que o Claude lê e mostra passa pela Anthropic como qualquer coisa que você mostra ao Claude.
