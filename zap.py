#!/usr/bin/env python3
"""zap.py — lê o WhatsApp do dono deste computador (SÓ LEITURA). Nunca envia mensagem.

Duas fontes, escolhidas sozinhas:
  Mac com WhatsApp Desktop (App Store): lê o banco que o próprio app mantém em
    ~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared (histórico completo, mídia já baixada).
  Windows, ou Mac sem WhatsApp Desktop: lê o messages.jsonl que o gateway.js (Baileys, só leitura) grava
    nesta pasta. Para isso o gateway precisa estar rodando (INSTALAR-WINDOWS.md).

Uso:
  python3 zap.py chats [filtro]                       # conversas (última msg, não lidas, tipo, nº msgs, nome)
  python3 zap.py resumo --horas 12                    # quem falou comigo na janela, quantas msgs, última
  python3 zap.py ler [filtro] --horas 6               # mensagens (filtro = parte do nome do chat; vazio = todos)
  python3 zap.py ler "maria" --desde "2026-12-22 06:00" --ate 12:00 -n 300
  python3 zap.py ler --horas 12 --transcrever         # áudios (e áudio de vídeos) viram texto, com cache
  python3 zap.py ler --horas 12 --midia               # imprime o caminho local de fotos, documentos e vídeos
  python3 zap.py ler "grupo x" --horas 6 --frames 6   # extrai 6 quadros de cada vídeo (precisa de ffmpeg)
  python3 zap.py doctor                               # checa WhatsApp Desktop, banco, chave, ffmpeg
  python3 zap.py local                                # transcrição local sem conta nenhuma (faster-whisper)

Transcrição de áudio, três jeitos (o script usa o primeiro disponível: openai → gemini → local):
  {"openai_api_key": "sk-..."}      em ~/zap-claude/config.json ou variável OPENAI_API_KEY
  {"gemini_api_key": "AIza..."}     ou variável GEMINI_API_KEY
  local, sem conta nenhuma:         python3 zap.py local   (instala faster-whisper num .venv e baixa o modelo small)
  {"transcricao": "local"}          força o local mesmo havendo chave; {"whisper_local_model": "base|small|medium"}
Horários no fuso do Mac.
"""
import argparse
import base64
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

WA = Path.home() / "Library/Group Containers/group.net.whatsapp.WhatsApp.shared"
DB = WA / "ChatStorage.sqlite"
# Pasta de trabalho: a do próprio script (normalmente ~/zap-claude). config.json, cache/ e modelos/ ficam nela.
CASA = Path(os.environ.get("ZAP_CLAUDE_HOME") or Path(__file__).resolve().parent)
CONFIG = CASA / "config.json"
CACHE_TXT = CASA / "cache" / "transcricoes"
CACHE_FRAMES = CASA / "cache" / "frames"
MODELOS = CASA / "modelos"
VENV = CASA / ".venv"
WIN = sys.platform == "win32"
VENV_PY = VENV / ("Scripts/python.exe" if WIN else "bin/python")
JSONL = CASA / "messages.jsonl"
NOMES = CASA / "nomes.json"
HELPER = Path(__file__).resolve().parent / "local_fw.py"
MODELOS_MB = {"tiny": 75, "base": 145, "small": 485, "medium": 1500, "large-v3": 3100}
UV_INSTALL = "https://astral.sh/uv/install.sh"
UV_INSTALL_WIN = "powershell -ExecutionPolicy ByPass -c \"irm https://astral.sh/uv/install.ps1 | iex\""


def fonte():
    """'desktop' (banco do WhatsApp Desktop no Mac) ou 'gateway' (messages.jsonl do gateway.js)."""
    if not WIN and DB.exists():
        return "desktop"
    return "gateway"
EPOCH = 978307200  # Core Data: segundos desde 2001-01-01
TZ = datetime.now().astimezone().tzinfo

TIPOS = {1: "imagem", 2: "vídeo", 3: "áudio", 4: "contato", 5: "localização", 6: "evento do grupo",
         7: "link", 8: "documento", 10: "chamada", 11: "gif", 14: "apagada", 15: "figurinha",
         59: "enquete"}
AUDIO, VIDEO = 3, 2
COM_ARQUIVO = {1, 2, 3, 8, 11}
SESSAO = {0: "individual", 1: "grupo"}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def quando(txt):
    """'HH:MM' (hoje), 'AAAA-MM-DD' (00:00) ou 'AAAA-MM-DD HH:MM' → datetime local."""
    if not txt:
        return None
    if len(txt) <= 5:
        h, mi = map(int, txt.split(":"))
        return datetime.now(TZ).replace(hour=h, minute=mi, second=0, microsecond=0)
    if len(txt) == 10:
        txt += " 00:00"
    return datetime.strptime(txt, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)


def fmt(ts):
    return datetime.fromtimestamp(ts + EPOCH, TZ).strftime("%d/%m %H:%M")


def config():
    if CONFIG.exists():
        try:
            return json.loads(CONFIG.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            sys.exit(f"config inválido: {CONFIG}")
    return {}


def chave(nome):
    v = (config().get(nome) or os.environ.get(nome.upper()) or "").strip()
    return None if not v or v.startswith("COLE-AQUI") else v


def conectar():
    if not DB.exists():
        sys.exit("banco do WhatsApp Desktop não encontrado. Instale o WhatsApp pela App Store, vincule ao celular "
                 f"e abra-o ao menos uma vez. Esperado em: {DB}")
    try:
        c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        c.execute("select 1 from ZWACHATSESSION limit 1")
    except sqlite3.OperationalError as e:
        sys.exit(f"não consegui ler o banco ({e}). Se for 'unable to open', dê Acesso Total ao Disco ao app que roda "
                 "este script (Ajustes do Sistema → Privacidade e Segurança → Acesso Total ao Disco).")
    c.create_function("norm", 1, norm)
    return c


def janela(a):
    desde, ate = quando(getattr(a, "desde", None)), quando(getattr(a, "ate", None))
    if getattr(a, "horas", None):
        desde = datetime.now(TZ) - timedelta(hours=a.horas)
    return desde, ate


# ── transcrição ──────────────────────────────────────────────────────────────

def _post(url, corpo, headers, timeout=180):
    req = urllib.request.Request(url, data=corpo, method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


AUDIO_MIME = {".mp3": ("mp3", "audio/mpeg"), ".m4a": ("m4a", "audio/mp4"), ".wav": ("wav", "audio/wav"),
              ".opus": ("ogg", "audio/ogg"), ".ogg": ("ogg", "audio/ogg")}  # WhatsApp grava .opus (contêiner ogg)


def ext_mime(caminho):
    return AUDIO_MIME.get(caminho.suffix.lower(), ("ogg", "audio/ogg"))


def whisper(caminho, key):
    b = uuid.uuid4().hex
    ext, mime = ext_mime(caminho)
    corpo = b"".join([
        f"--{b}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nwhisper-1\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\npt\r\n".encode(),
        f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio.{ext}\"\r\n"
        f"Content-Type: {mime}\r\n\r\n".encode(), caminho.read_bytes(), f"\r\n--{b}--\r\n".encode()])
    r = _post("https://api.openai.com/v1/audio/transcriptions", corpo,
              {"Authorization": f"Bearer {key}", "Content-Type": f"multipart/form-data; boundary={b}"})
    return (r.get("text") or "").strip()


def gemini(caminho, key):
    mime = ext_mime(caminho)[1]
    corpo = json.dumps({"contents": [{"parts": [
        {"text": "Transcreva este áudio em português do Brasil, fielmente, sem comentários. Só o texto."},
        {"inline_data": {"mime_type": mime, "data": base64.b64encode(caminho.read_bytes()).decode()}}]}]}).encode()
    r = _post(f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}",
              corpo, {"Content-Type": "application/json"})
    try:
        return r["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError):
        return ""


def modelo_local_nome():
    return config().get("whisper_local_model") or "small"


def modelo_local_pronto(nome=None):
    nome = nome or modelo_local_nome()
    return any(MODELOS.glob(f"models--*faster-whisper-{nome}")) if MODELOS.exists() else False


def whisper_local(caminho):
    """faster-whisper dentro do .venv ao lado do script. Sem internet depois de instalado."""
    if not VENV_PY.exists():
        return "[transcrição local: rode python3 zap.py local]"
    r = subprocess.run([str(VENV_PY), "-I", str(HELPER), str(caminho), modelo_local_nome(), str(MODELOS)],
                       capture_output=True, timeout=1800)
    texto = r.stdout.decode(errors="replace").strip()
    if r.returncode != 0:
        return f"[transcrição local falhou: {r.stderr.decode(errors='replace').strip().splitlines()[-1][:160]}]"
    return texto or "[áudio sem fala]"


def modo_transcricao():
    forcado = (config().get("transcricao") or "").lower()
    if forcado in ("openai", "gemini", "local"):
        return forcado
    if chave("openai_api_key"):
        return "openai"
    if chave("gemini_api_key"):
        return "gemini"
    if VENV_PY.exists() and modelo_local_pronto():
        return "local"
    return None


def transcrever_arquivo(caminho):
    modo = modo_transcricao()
    if modo == "openai":
        return whisper(caminho, chave("openai_api_key"))
    if modo == "gemini":
        return gemini(caminho, chave("gemini_api_key"))
    if modo == "local":
        return whisper_local(caminho)
    return "[sem transcrição: configure openai_api_key ou gemini_api_key, ou instale a local (zap.py modelo small)]"


def audio_do_video(mp4, destino):
    if not shutil.which("ffmpeg"):
        return None
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-vn", "-ac", "1", "-ar", "16000",
                        "-b:a", "48k", str(destino)], capture_output=True)
    return destino if r.returncode == 0 and destino.exists() and destino.stat().st_size > 0 else None


def transcricao(pk, rel, tipo):
    """Texto do áudio da mensagem pk (banco do WhatsApp Desktop)."""
    return transcricao_arquivo(pk, WA / "Message" / rel if rel else None, tipo)


def transcricao_arquivo(chave_cache, arq, tipo):
    """Texto do áudio (ou da fala do vídeo) em arq, com cache em disco."""
    CACHE_TXT.mkdir(parents=True, exist_ok=True)
    f = CACHE_TXT / f"{chave_cache}.txt"
    if modo_transcricao() == "local":
        f = CACHE_TXT / f"{chave_cache}.local.txt"
    if f.exists():
        return f.read_text(encoding="utf-8")
    if not arq or not arq.exists():
        return None
    pk = chave_cache
    if tipo == VIDEO and modo_transcricao() != "local":
        tmp = Path(tempfile.gettempdir()) / f"zap_{pk}.mp3"
        arq = audio_do_video(arq, tmp)
        if not arq:
            return "[vídeo: ffmpeg ausente ou sem trilha de áudio]"
    try:
        t = transcrever_arquivo(arq) or "[áudio vazio]"
    except urllib.error.HTTPError as e:  # chave inválida, cota, modelo
        detalhe = e.read(300).decode("utf-8", "replace").replace("\n", " ")
        return f"[transcrição falhou: HTTP {e.code} {detalhe}]"
    except Exception as e:  # rede, timeout
        return f"[transcrição falhou: {e.__class__.__name__}: {e}]"
    if not t.startswith("["):
        f.write_text(t, encoding="utf-8")
    return t


def quadros(pk, rel, dur, n):
    return quadros_arquivo(pk, WA / "Message" / rel if rel else None, dur, n)


def quadros_arquivo(chave_cache, arq, dur, n):
    """Extrai n quadros do vídeo para a pasta de cache e devolve os caminhos."""
    pasta = CACHE_FRAMES / str(chave_cache)
    if pasta.exists() and any(pasta.iterdir()):
        return sorted(str(p) for p in pasta.iterdir())
    if not arq or not arq.exists() or not shutil.which("ffmpeg"):
        return []
    pasta.mkdir(parents=True, exist_ok=True)
    fps = n / max(float(dur or 0), 1.0)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(arq), "-vf", f"fps={fps:.4f},scale=640:-2",
                    "-frames:v", str(n), str(pasta / "q%02d.jpg")], capture_output=True)
    return sorted(str(p) for p in pasta.iterdir())


# ── nomes ─────────────────────────────────────────────────────────────────────

def mapa_de_nomes(c):
    nomes = {}
    for jid, nome in c.execute("select ZCONTACTJID, ZPARTNERNAME from ZWACHATSESSION where ZSESSIONTYPE = 0"):
        if jid and nome:
            nomes[jid] = nome
    for jid, nome in c.execute("select ZJID, ZPUSHNAME from ZWAPROFILEPUSHNAME"):
        if jid and nome:
            nomes.setdefault(jid, nome)
    return nomes


# ── fonte gateway (messages.jsonl) ────────────────────────────────────────────

def carregar_jsonl():
    if not JSONL.exists():
        sys.exit(f"ainda não há mensagens: {JSONL} não existe. O gateway está rodando e pareado? "
                 "(python3 zap.py doctor)")
    nomes = {}
    if NOMES.exists():
        try:
            nomes = json.loads(NOMES.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    regs = []
    for raw in JSONL.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(raw)
        except json.JSONDecodeError:
            continue
        r["chat_nome"] = nomes.get(r["chat"]) or r.get("chat_nome") or r["chat"].split("@")[0]
        if not r.get("eu"):
            r["de_nome"] = nomes.get(r["de"]) or r.get("de_nome") or ("~" + r["de"].split("@")[0][-4:])
        regs.append(r)
    regs.sort(key=lambda r: r["ts"])
    return regs


def jsonl_tipo(r):
    return {"audio": AUDIO, "video": VIDEO, "imagem": 1, "documento": 8, "figurinha": 15,
            "contato": 4, "localizacao": 5, "enquete": 59, "texto": 0}.get(r["tipo"], 0)


def jsonl_filtrar(regs, filtro, desde, ate):
    f = norm(filtro)
    out = []
    for r in regs:
        if f and f not in norm(r["chat_nome"]):
            continue
        if desde and r["ts"] < desde.timestamp():
            continue
        if ate and r["ts"] > ate.timestamp():
            continue
        out.append(r)
    return out


def fmt_ts(ts):
    return datetime.fromtimestamp(ts, TZ).strftime("%d/%m %H:%M")


def jsonl_chats(a):
    regs = carregar_jsonl()
    por = {}
    for r in regs:
        c = por.setdefault(r["chat"], {"nome": r["chat_nome"], "grupo": r["grupo"], "n": 0, "ult": 0})
        c["n"] += 1
        c["ult"] = max(c["ult"], r["ts"])
    linhas = [c for c in por.values() if norm(a.filtro) in norm(c["nome"])]
    linhas.sort(key=lambda c: -c["ult"])
    print("última       tipo        msgs  conversa")
    for c in linhas[: a.n]:
        print(f"{fmt_ts(c['ult']):12} {'grupo' if c['grupo'] else 'individual':10} {c['n']:5}  {c['nome']}")


def jsonl_resumo(a, desde, ate):
    regs = jsonl_filtrar(carregar_jsonl(), "", desde, ate)
    if not a.incluir_minhas:
        regs = [r for r in regs if not r.get("eu")]
    por = {}
    for r in regs:
        c = por.setdefault(r["chat"], {"nome": r["chat_nome"], "grupo": r["grupo"], "n": 0, "ult": 0, "txt": ""})
        c["n"] += 1
        if r["ts"] >= c["ult"]:
            c["ult"], c["txt"] = r["ts"], r["texto"] or f"[{r['tipo']}]"
    linhas = sorted(por.values(), key=lambda c: -c["ult"])
    print(f"desde {desde.strftime('%d/%m %H:%M')}{' até ' + ate.strftime('%d/%m %H:%M') if ate else ''}: "
          f"{len(linhas)} conversas, {sum(c['n'] for c in linhas)} mensagens{'' if a.incluir_minhas else ' recebidas'}")
    for c in linhas:
        print(f"{fmt_ts(c['ult'])}  {'grupo' if c['grupo'] else 'individual':10} {c['n']:4}  {c['nome']}  →  "
              f"{c['txt'].replace(chr(10), ' ')[:70]}")
    if not linhas:
        print("(nada nessa janela)")


def jsonl_ler(a, desde, ate):
    regs = jsonl_filtrar(carregar_jsonl(), a.filtro, desde, ate)[-a.n:]
    chats = {r["chat"] for r in regs}
    for r in regs:
        mtipo = jsonl_tipo(r)
        quem = "você" if r.get("eu") else (r["de_nome"] if r["grupo"] else r["chat_nome"])
        corpo = (r["texto"] or "").replace("\n", " ⏎ ")
        extras = []
        if r["tipo"] != "texto":
            rot = r["tipo"]
            if r.get("dur"):
                rot += f" {int(r['dur'])}s"
            arq = CASA / r["arquivo"] if r.get("arquivo") else None
            if mtipo in (AUDIO, VIDEO) and a.transcrever:
                t = transcricao_arquivo(r["id"], arq, mtipo)
                extras.append(f"🎤 {t}" if t else "(mídia não disponível: mensagem do histórico, antes do pareamento)")
            if mtipo == VIDEO and a.frames:
                qs = quadros_arquivo(r["id"], arq, r.get("dur"), a.frames)
                extras.append("quadros: " + (" ".join(qs) if qs else "(ffmpeg ausente ou vídeo não disponível)"))
            if a.midia and mtipo in COM_ARQUIVO:
                extras.append(str(arq) if arq and arq.exists() else "(mídia não disponível)")
            corpo = f"[{rot}] {corpo}".strip()
        pref = f"{r['chat_nome']} | " if len(chats) > 1 else ""
        print(f"[{fmt_ts(r['ts'])}] {pref}{quem}: {corpo}" + "".join(f"\n    {e}" for e in extras))
    if not regs:
        print("(nada nessa janela)")


# ── comandos ──────────────────────────────────────────────────────────────────

def cmd_chats(a):
    if fonte() == "gateway":
        return jsonl_chats(a)
    c = conectar()
    q = """select s.ZPARTNERNAME, s.ZSESSIONTYPE, s.ZUNREADCOUNT, count(m.Z_PK), max(m.ZMESSAGEDATE)
           from ZWACHATSESSION s left join ZWAMESSAGE m on m.ZCHATSESSION = s.Z_PK
           where s.ZSESSIONTYPE in (0, 1) and s.ZCONTACTJID not like 'status%' and norm(s.ZPARTNERNAME) like ?
           group by s.Z_PK order by max(m.ZMESSAGEDATE) desc limit ?"""
    print("última       não lidas  tipo        msgs  conversa")
    for nome, tipo, nl, n, ult in c.execute(q, (f"%{norm(a.filtro)}%", a.n)):
        print(f"{fmt(ult) if ult else '-':12} {nl or 0:>9}  {SESSAO.get(tipo, tipo):10} {n:5}  {nome}")


def cmd_resumo(a):
    c = conectar()
    desde, ate = janela(a)
    if not desde:
        desde = datetime.now(TZ) - timedelta(hours=12)
    if fonte() == "gateway":
        return jsonl_resumo(a, desde, ate)
    filtros, params = ["m.ZMESSAGEDATE >= ?", "s.ZSESSIONTYPE in (0, 1)", "s.ZCONTACTJID not like 'status%'"], \
        [desde.timestamp() - EPOCH]
    if ate:
        filtros.append("m.ZMESSAGEDATE <= ?"); params.append(ate.timestamp() - EPOCH)
    if not a.incluir_minhas:
        filtros.append("m.ZISFROMME = 0")
    q = f"""select s.Z_PK, s.ZPARTNERNAME, s.ZSESSIONTYPE, count(*), max(m.ZMESSAGEDATE)
            from ZWAMESSAGE m join ZWACHATSESSION s on s.Z_PK = m.ZCHATSESSION
            where {' and '.join(filtros)} group by s.Z_PK order by max(m.ZMESSAGEDATE) desc"""
    rows = []
    for spk, nome, tipo, n, ult in c.execute(q, params).fetchall():
        r = c.execute("""select coalesce(nullif(ZTEXT,''), '[' || coalesce(ZMESSAGETYPE,'?') || ']') from ZWAMESSAGE
                         where ZCHATSESSION = ? and ZMESSAGEDATE = ? limit 1""", (spk, ult)).fetchone()
        rows.append((nome, tipo, n, ult, r[0] if r else ""))
    print(f"desde {desde.strftime('%d/%m %H:%M')}{' até ' + ate.strftime('%d/%m %H:%M') if ate else ''}: "
          f"{len(rows)} conversas, {sum(r[2] for r in rows)} mensagens"
          f"{'' if a.incluir_minhas else ' recebidas'}")
    for nome, tipo, n, ult, ultima in rows:
        ultima = (ultima or "").replace("\n", " ")
        for k, v in TIPOS.items():
            ultima = ultima.replace(f"[{k}]", f"[{v}]")
        print(f"{fmt(ult)}  {SESSAO.get(tipo, tipo):10} {n:4}  {nome}  →  {ultima[:70]}")
    if not rows:
        print("(nada nessa janela)")


def cmd_ler(a):
    c = conectar()
    desde, ate = janela(a)
    if not a.filtro and not desde:
        sys.exit("sem filtro de nome, informe uma janela (--horas, --desde)")
    if fonte() == "gateway":
        return jsonl_ler(a, desde, ate)
    filtros, params = ["norm(s.ZPARTNERNAME) like ?", "s.ZSESSIONTYPE in (0, 1)", "s.ZCONTACTJID not like 'status%'"], \
        [f"%{norm(a.filtro)}%"]
    if desde:
        filtros.append("m.ZMESSAGEDATE >= ?"); params.append(desde.timestamp() - EPOCH)
    if ate:
        filtros.append("m.ZMESSAGEDATE <= ?"); params.append(ate.timestamp() - EPOCH)
    q = f"""select * from (
              select m.Z_PK, m.ZMESSAGEDATE, s.ZPARTNERNAME, s.ZSESSIONTYPE, m.ZISFROMME, m.ZMESSAGETYPE, m.ZTEXT,
                     nullif(pn.ZPUSHNAME,'') as autor, gm.ZMEMBERJID,
                     i.ZMEDIALOCALPATH, i.ZTITLE, i.ZMOVIEDURATION
              from ZWAMESSAGE m
              join ZWACHATSESSION s on s.Z_PK = m.ZCHATSESSION
              left join ZWAGROUPMEMBER gm on gm.Z_PK = m.ZGROUPMEMBER
              left join ZWAPROFILEPUSHNAME pn on pn.ZJID = gm.ZMEMBERJID
              left join ZWAMEDIAITEM i on i.ZMESSAGE = m.Z_PK
              where {' and '.join(filtros)}
              order by m.ZMESSAGEDATE desc limit ?) order by ZMESSAGEDATE"""
    linhas = c.execute(q, (*params, a.n)).fetchall()
    chats = {r[2] for r in linhas}
    nomes = mapa_de_nomes(c)
    for pk, data, chat, stipo, eu, mtipo, texto, autor, membro, mpath, titulo, dur in linhas:
        autor = autor or nomes.get(membro) or (f"~{membro.split('@')[0][-4:]}" if membro else None)
        quem = "você" if eu else (autor if stipo == 1 else chat) or "?"
        corpo = (texto or "").replace("\n", " ⏎ ")
        extras = []
        if mtipo in TIPOS:
            rot = TIPOS[mtipo]
            if mtipo in (AUDIO, VIDEO) and dur:
                rot += f" {int(dur)}s"
            if mtipo == 8 and titulo:
                rot += f" {titulo}"
            if mtipo in (AUDIO, VIDEO) and a.transcrever:
                t = transcricao(pk, mpath, mtipo)
                extras.append(f"🎤 {t}" if t else "(arquivo não baixado no Mac: abra a conversa no WhatsApp Desktop)")
            if mtipo == VIDEO and a.frames:
                qs = quadros(pk, mpath, dur, a.frames)
                extras.append("quadros: " + (" ".join(qs) if qs else "(ffmpeg ausente ou vídeo não baixado)"))
            if mtipo in COM_ARQUIVO and a.midia and mpath:
                arq = WA / "Message" / mpath
                extras.append(str(arq) if arq.exists() else "(arquivo não baixado no Mac)")
            corpo = f"[{rot}] {corpo}".strip()
        pref = f"{chat} | " if len(chats) > 1 else ""
        print(f"[{fmt(data)}] {pref}{quem}: {corpo}" + "".join(f"\n    {e}" for e in extras))
    if not linhas:
        print("(nada nessa janela)")


def uv_bin():
    cand = Path.home() / ".local/bin" / ("uv.exe" if WIN else "uv")
    return shutil.which("uv") or (str(cand) if cand.exists() else None)


def cmd_local(a):
    """Instala a transcrição local: uv (se faltar) → .venv com Python 3.12 → faster-whisper → modelo."""
    nome = a.modelo
    if nome not in MODELOS_MB:
        sys.exit(f"modelo desconhecido: {nome}. Opções: {', '.join(MODELOS_MB)}")
    uv = uv_bin()
    if not uv:
        print("instalando o uv (gerenciador de Python, da Astral), uma vez só ...")
        r = subprocess.run(UV_INSTALL_WIN if WIN else f"curl -LsSf {UV_INSTALL} | sh", shell=True, capture_output=True)
        uv = uv_bin()
        if not uv:
            sys.exit(f"não consegui instalar o uv: {r.stderr.decode(errors='replace')[-300:]}")
    if not VENV_PY.exists():
        print("criando o ambiente Python em .venv ...")
        r = subprocess.run([uv, "venv", "-q", "-p", "3.12", str(VENV)], capture_output=True)
        if r.returncode != 0:
            sys.exit(f"uv venv falhou: {r.stderr.decode(errors='replace')[-300:]}")
    print("instalando faster-whisper (pode levar 1 a 3 minutos) ...")
    r = subprocess.run([uv, "pip", "install", "-q", "--python", str(VENV_PY), "faster-whisper"], capture_output=True)
    if r.returncode != 0:
        sys.exit(f"instalação falhou: {r.stderr.decode(errors='replace')[-400:]}")
    MODELOS.mkdir(parents=True, exist_ok=True)
    print(f"baixando o modelo {nome} (~{MODELOS_MB[nome]} MB), uma vez só ...")
    r = subprocess.run([str(VENV_PY), "-I", str(HELPER), "--baixar", nome, str(MODELOS)], capture_output=True)
    if r.returncode != 0:
        sys.exit(f"download do modelo falhou: {r.stderr.decode(errors='replace')[-300:]}")
    print(r.stdout.decode().strip())
    cfg = config()
    if nome != "small" or cfg.get("whisper_local_model"):
        cfg["whisper_local_model"] = nome
        CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        CONFIG.chmod(0o600)
    print(f"pronto. transcrição de áudio agora: {modo_transcricao()}"
          + ("" if modo_transcricao() == "local" else '  (há chave configurada; para forçar o local, "transcricao": "local" no config.json)'))


def cmd_doctor(_a):
    ok = lambda b: "OK " if b else "FALTA"
    print(f"fonte: {fonte()}  ({'banco do WhatsApp Desktop' if fonte() == 'desktop' else 'messages.jsonl do gateway.js'})")
    if fonte() == "desktop":
        print(f"OK  WhatsApp Desktop em /Applications" if Path("/Applications/WhatsApp.app").exists() else "FALTA WhatsApp Desktop")
        try:
            c = conectar()
            n, ult = c.execute("select count(*), max(ZMESSAGEDATE) from ZWAMESSAGE").fetchone()
            print(f"OK  leitura do banco: {n} mensagens, última em {fmt(ult) if ult else '-'}")
        except SystemExit as e:
            print(f"FALTA {e}")
        rodando = subprocess.run(["pgrep", "-x", "WhatsApp"], capture_output=True).returncode == 0
        print(f"{ok(rodando)} WhatsApp Desktop aberto agora (precisa estar aberto para o banco se atualizar)")
    else:
        print(f"{ok(shutil.which('node'))} node (gateway precisa: nodejs.org, versão LTS)")
        print(f"{ok((CASA / 'node_modules').exists())} dependências do gateway instaladas (npm install)")
        print(f"{ok((CASA / 'auth' / 'creds.json').exists())} pareado com o celular (auth/creds.json)")
        if JSONL.exists():
            regs = carregar_jsonl()
            print(f"OK  messages.jsonl: {len(regs)} mensagens, última em {fmt_ts(regs[-1]['ts']) if regs else '-'}")
        else:
            print("FALTA messages.jsonl (o gateway ainda não gravou nada: está rodando?)")
        if WIN:
            r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq node.exe"], capture_output=True, text=True)
            print(f"{ok('node.exe' in r.stdout)} algum node.exe rodando agora (o gateway)")
        else:
            r = subprocess.run(["pgrep", "-f", "gateway.js"], capture_output=True)
            print(f"{ok(r.returncode == 0)} gateway.js rodando agora")
    print(f"{ok(chave('openai_api_key'))} openai_api_key   {ok(chave('gemini_api_key'))} gemini_api_key   "
          f"(em {CONFIG} ou variável de ambiente)")
    print(f"{ok(VENV_PY.exists())} transcrição local instalada (.venv)   {ok(modelo_local_pronto())} modelo local "
          f"{modelo_local_nome()}{'' if VENV_PY.exists() else '   (python3 zap.py local)'}")
    print(f"{ok(shutil.which('ffmpeg'))} ffmpeg (só para vídeo: brew install ffmpeg)")
    modo = modo_transcricao()
    print(f"{ok(modo)} transcrição de áudio: {modo or 'nenhuma configurada (texto funciona; áudio fica sem transcrever)'}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    ch = sub.add_parser("chats", help="lista conversas")
    ch.add_argument("filtro", nargs="?", default=""); ch.add_argument("-n", type=int, default=60)
    ch.set_defaults(f=cmd_chats)

    rs = sub.add_parser("resumo", help="quem falou comigo na janela")
    rs.add_argument("--horas", type=float); rs.add_argument("--desde"); rs.add_argument("--ate")
    rs.add_argument("--incluir-minhas", action="store_true", help="conta também o que eu mandei")
    rs.set_defaults(f=cmd_resumo)

    le = sub.add_parser("ler", help="mensagens de uma conversa ou de todas")
    le.add_argument("filtro", nargs="?", default="")
    le.add_argument("--desde"); le.add_argument("--ate"); le.add_argument("--horas", type=float)
    le.add_argument("-n", type=int, default=120)
    le.add_argument("--transcrever", action="store_true", help="áudios e vídeos viram texto")
    le.add_argument("--midia", action="store_true", help="imprime caminho local de fotos/documentos/vídeos")
    le.add_argument("--frames", type=int, default=0, help="extrai N quadros de cada vídeo")
    le.set_defaults(f=cmd_ler)

    sub.add_parser("doctor", help="checa a instalação").set_defaults(f=cmd_doctor)

    lo = sub.add_parser("local", help="instala a transcrição local (faster-whisper), sem conta nenhuma")
    lo.add_argument("--modelo", default="small", help="tiny, base, small (padrão), medium, large-v3")
    lo.set_defaults(f=cmd_local)

    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
