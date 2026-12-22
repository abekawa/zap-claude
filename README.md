# zap-claude

Deixa o Claude (app Claude para Mac, aba Code) **ler** o seu WhatsApp. Só leitura: nunca envia nada.

Funciona lendo o banco local que o **WhatsApp Desktop** (app da App Store) mantém no Mac. Não usa Baileys,
não pareia nada novo, não precisa de servidor. Um arquivo Python sem dependências.

- Texto, fotos, documentos: direto.
- Áudio: transcrito pela OpenAI (Whisper), pelo Gemini, ou **localmente** com faster-whisper (sem conta nenhuma; `python3 zap.py local`).
- Vídeo: fala transcrita e quadros extraídos (ffmpeg).

## Para instalar: cole isto no Claude

Abra o app Claude → **Code** → qualquer pasta → cole:

```
Oi. Eu não sou programador. Meu sócio preparou um kit para você ler o meu WhatsApp neste Mac, só em modo leitura. Faça o seguinte:

1. Rode: git clone https://github.com/abekawa/zap-claude.git ~/zap-claude
   (se o git pedir para instalar ferramentas, me avise que vai aparecer uma janela do macOS e eu clico em Instalar; se não der certo, use: mkdir -p ~/zap-claude && curl -L https://github.com/abekawa/zap-claude/archive/refs/heads/main.tar.gz | tar xz --strip-components=1 -C ~/zap-claude)
2. Leia ~/zap-claude/INSTALAR.md e siga até o fim, na ordem, me explicando cada passo em uma frase simples. Só me pergunte algo quando for realmente necessário.

Regras: não altere os arquivos do kit; nunca envie nada pelo WhatsApp; não guarde conteúdo das conversas fora da resposta; não mostre chaves no chat.
```

Depois de instalado, abra o Claude na pasta `~/zap-claude` e pergunte em português: "o que me falaram hoje de manhã?".

## Requisitos

| | |
|---|---|
| macOS | 12.1 ou mais novo (exigência do WhatsApp Desktop atual) |
| WhatsApp Desktop | da App Store, vinculado ao celular, **aberto** (WhatsApp Web no navegador não serve) |
| Claude | app para Mac com a aba Code (plano Pro ou acima) |
| Python 3 | o do macOS serve (ele instala as ferramentas de linha de comando se pedir) |
| Transcrição de áudio | chave OpenAI, chave Gemini, ou `python3 zap.py local` (faster-whisper, sem Homebrew; 20 s de áudio em ~10 s num Intel de 2018) |
| ffmpeg | só para extrair quadros de vídeo (`--frames`) |

## Uso manual

```bash
python3 ~/zap-claude/zap.py doctor                       # checa tudo
python3 ~/zap-claude/zap.py chats                        # conversas
python3 ~/zap-claude/zap.py resumo --horas 12            # quem falou comigo
python3 ~/zap-claude/zap.py ler maria --horas 24 --transcrever
python3 ~/zap-claude/zap.py ler --desde 06:00 --ate 12:00 --transcrever --midia
python3 ~/zap-claude/zap.py local                        # instala transcrição local (sem conta)
```

## Arquivos

- `zap.py`: o script.
- `local_fw.py`: transcrição local (faster-whisper), chamado pelo `zap.py`.
- `CLAUDE.md`: regras e exemplos para o Claude quando aberto nesta pasta.
- `INSTALAR.md`: roteiro que o Claude segue para instalar.
- `SOCORRO.md`: o que fazer quando algo falha.
- `PLANO-B.md`: Mac antigo demais para o WhatsApp Desktop.

Atualizar: `git -C ~/zap-claude pull`.

## Privacidade

As conversas ficam no Mac. Só o áudio vai para a OpenAI ou Google, se você escolher uma dessas para transcrever;
com a transcrição local nem isso. O que o Claude lê e mostra passa pela Anthropic como qualquer coisa que você mostra ao Claude.
