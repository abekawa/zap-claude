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
- Local: `rode python3 zap.py local` → a instalação local não foi feita ou o `.venv` sumiu; rode `python3 ~/zap-claude/zap.py local` de novo. `transcrição local falhou: ...` → mostre a mensagem; quase sempre é falta de internet no primeiro uso do modelo.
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
Troque para um modelo menor: `python3 ~/zap-claude/zap.py local --modelo base`. Ou use uma chave (INSTALAR.md 3a).
Para voltar ao `small`: `python3 ~/zap-claude/zap.py local --modelo small`.

## `zap.py local` falhou
- "não consegui instalar o uv" → sem internet, ou o `curl` foi bloqueado. Tentar de novo; se persistir, instalar o uv pelo site astral.sh/uv e repetir.
- "instalação falhou" → mostre as últimas linhas. Em geral é internet. Repetir o comando resolve; ele continua de onde parou.
- "download do modelo falhou" → internet. Repetir.

## Windows: `node`, `python` ou `git` "não é reconhecido"
Acabou de instalar pelo winget? O terminal antigo não enxerga. Feche e abra o Claude de novo, ou abra um terminal
novo. Se persistir, o winget não instalou: baixe o instalador em nodejs.org (LTS), python.org (marque "Add to PATH")
ou git-scm.com.

## Windows: o QR não apareceu ou está ilegível
Abra a imagem: `cmd //c start ~/zap-claude/qr.png` (PowerShell: `start ~/zap-claude/qr.png`). O QR expira em ~20 s
e o arquivo é regravado; se o celular disser "inválido", feche e abra a imagem de novo. Se não existir `qr.png`,
veja `tail -n 20 ~/zap-claude/gateway.log`: erro `405` ou `428` é versão do WhatsApp recusada; rode
`cd ~/zap-claude && npm install @whiskeysockets/baileys@latest` e reinicie o gateway.

## Windows: `doctor` diz que o gateway não está rodando
Inicie escondido: `wscript "$APPDATA/Microsoft/Windows/Start Menu/Programs/Startup/zap-claude.vbs"`. Se o arquivo não
existir, refaça o passo 4 do INSTALAR-WINDOWS.md. Para ver o motivo de ele ter caído: `tail -n 30 ~/zap-claude/gateway.log`.
Se o log disser "DESCONECTADO pelo celular": o dono removeu o dispositivo no WhatsApp; apague a pasta `auth/`
(`rm -rf ~/zap-claude/auth`) e repita o passo 3 (QR).

## Windows: áudio do histórico aparece "mídia não disponível"
Esperado: mídia anterior ao pareamento não é baixada. Só o que chegar daqui em diante tem arquivo e transcrição.

## Windows: dois gateways ao mesmo tempo
Sintoma: desconecta e reconecta sem parar. Só pode haver um `node gateway.js`. Feche todos (`taskkill //F //IM node.exe`
no Git Bash, `taskkill /F /IM node.exe` no PowerShell) e inicie um só pelo `.vbs`.
