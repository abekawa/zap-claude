# SOCORRO.md — quando algo falha

## Acesso ao disco
`doctor` ou `chats` falha com "unable to open database file" ou "não consegui ler o banco", mas o arquivo existe.
O macOS está bloqueando a pasta do WhatsApp. Guie o dono: Ajustes do Sistema → Privacidade e Segurança → Acesso
Total ao Disco → "+" → app Claude em Aplicativos (e o Terminal, se estiver usando um). Fechar e abrir o Claude,
repetir `python3 ~/zap-claude/zap.py doctor`. Não copie o banco para outro lugar nem mude permissões do WhatsApp.

## Áudio não transcreve
Áudios aparecem como `[áudio 20s]` sem 🎤, ou com `[sem transcrição]`, ou `[transcrição falhou: HTTP ...]`.
Rode `doctor` e veja a linha "transcrição de áudio":
- `nenhuma configurada` → a chave não foi salva. `open -e ~/zap-claude/config.json` para o dono conferir aspas, espaços e Cmd+S. Ou instale a local (INSTALAR.md 3b).
- HTTP 401 → chave errada ou revogada. Gerar outra e colar de novo.
- HTTP 429 ou "insufficient_quota" → conta sem crédito (OpenAI → Billing).
- `(arquivo não baixado no Mac)` → o WhatsApp Desktop não baixou a mídia. Abrir aquela conversa no WhatsApp Desktop e ligar download automático em Ajustes → Armazenamento e dados.
- Local: `whisper-cli ausente` → `brew install whisper-cpp`; `sem modelo` → `python3 ~/zap-claude/zap.py modelo small`; `ffmpeg ausente` → `brew install ffmpeg`.
Nunca mostre a chave no chat.

## Poucas conversas, conversas velhas ou "(nada nessa janela)"
O WhatsApp Desktop está fechado ou não sincronizou. Pedir ao dono: abrir e deixar aberto; conferir no celular em
Dispositivos conectados se este Mac aparece (se não, conectar de novo pelo QR); esperar alguns minutos. Repetir
`chats -n 10` e olhar a hora da última mensagem.

## python3 não existe ou pede ferramentas
Janela do macOS → o dono clica em Instalar, espera, roda `python3 --version`. Sem janela → `xcode-select --install`.
Script dá erro com python3 funcionando → mostre as 3 últimas linhas do erro em português simples; não reescreva o
script. Quase sempre é WhatsApp Desktop ausente ou acesso ao disco.

## Nome de quem falou aparece como ~1234
O WhatsApp Desktop não tem o contato daquela pessoa do grupo. É normal e melhora com o tempo. Não há o que corrigir.

## Transcrição local muito lenta
Troque o modelo: `python3 ~/zap-claude/zap.py modelo base` e, no `config.json`, acrescente
`"whisper_local_model": "~/zap-claude/modelos/ggml-base.bin"`. Ou use uma chave (INSTALAR.md 3a).
