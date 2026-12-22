#!/usr/bin/env python3
"""zap.py — lê o WhatsApp do dono deste Mac pelo banco local do WhatsApp Desktop (SÓ LEITURA).

Não usa Baileys, não pareia nada novo e não envia mensagem. Fonte: o banco que o próprio WhatsApp
Desktop (App Store) mantém em ~/Library/Group Containers/group.net.whatsapp.WhatsApp.shared.
Enquanto o WhatsApp Desktop estiver aberto e vinculado ao celular, o banco se mantém atualizado.

Uso:
  python3 zap.py chats [filtro]                       # conversas (última msg, não lidas, tipo, nº msgs, nome)
  python3 zap.py resumo --horas 12                    # quem falou comigo na janela, quantas msgs, última
  python3 zap.py ler [filtro] --horas 6               # mensagens (filtro = parte do nome do chat; vazio = todos)
  python3 zap.py ler "maria" --desde "2026-12-22 06:00" --ate 12:00 -n 300
  python3 zap.py ler --horas 12 --transcrever         # áudios (e áudio de vídeos) viram texto, com cache
  python3 zap.py ler --horas 12 --midia               # imprime o caminho local de fotos, documentos e vídeos
  python3 zap.py ler "grupo x" --horas 6 --frames 6   # extrai 6 quadros de cada vídeo (precisa de ffmpeg)
  python3 zap.py doctor                               # checa WhatsApp Desktop, banco, chave, ffmpeg

Transcrição de áudio, três jeitos (o script usa o primeiro disponível: openai → gemini → local):
  {"openai_api_key": "sk-..."}      em ~/zap-claude/config.json ou variável OPENAI_API_KEY
  {"gemini_api_key": "AIza..."}     ou variável GEMINI_API_KEY
  local, sem conta nenhuma:         brew install whisper-cpp ffmpeg  +  python3 zap.py modelo small
  {"transcricao": "local"}          força o local mesmo havendo chave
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
MODELOS_URL = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-{}.bin"
MODELOS_MB = {"tiny": 75, "base": 142, "small": 466, "medium": 1500, "large-v3-turbo": 1600}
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


def modelo_local():
    """Caminho do modelo ggml configurado ou o maior que houver em modelos/ ao lado do script."""
    cfg = config().get("whisper_local_model")
    if cfg and Path(cfg).expanduser().exists():
        return Path(cfg).expanduser()
    ordem = ["large-v3-turbo", "medium", "small", "base", "tiny"]
    for nome in ordem:
        f = MODELOS / f"ggml-{nome}.bin"
        if f.exists():
            return f
    return None


def whisper_cli():
    return shutil.which("whisper-cli") or shutil.which("whisper-cpp")


def whisper_local(caminho):
    """whisper.cpp no próprio Mac: converte para wav 16 kHz mono e transcreve. Sem internet."""
    modelo, cli = modelo_local(), whisper_cli()
    if not cli:
        return "[transcrição local: whisper-cli ausente (brew install whisper-cpp)]"
    if not modelo:
        return "[transcrição local: sem modelo (python3 zap.py modelo small)]"
    if not shutil.which("ffmpeg"):
        return "[transcrição local: ffmpeg ausente (brew install ffmpeg)]"
    wav = Path(tempfile.gettempdir()) / f"zap_{uuid.uuid4().hex}.wav"
    try:
        r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(caminho), "-ar", "16000", "-ac", "1",
                            "-c:a", "pcm_s16le", str(wav)], capture_output=True)
        if r.returncode != 0:
            return f"[transcrição local: ffmpeg falhou: {r.stderr.decode(errors='replace')[:120]}]"
        threads = str(max(2, (os.cpu_count() or 4) - 1))
        r = subprocess.run([cli, "-m", str(modelo), "-l", "pt", "-t", threads, "-nt", "-np", "-f", str(wav)],
                           capture_output=True, timeout=900)
        texto = " ".join(l.strip() for l in r.stdout.decode(errors="replace").splitlines() if l.strip())
        if r.returncode != 0 and not texto:
            return f"[transcrição local falhou: {r.stderr.decode(errors='replace')[-160:]}]"
        return texto
    finally:
        wav.unlink(missing_ok=True)


def modo_transcricao():
    forcado = (config().get("transcricao") or "").lower()
    if forcado in ("openai", "gemini", "local"):
        return forcado
    if chave("openai_api_key"):
        return "openai"
    if chave("gemini_api_key"):
        return "gemini"
    if whisper_cli() and modelo_local():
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
    """Texto do áudio da mensagem pk (áudio ou vídeo), com cache em disco."""
    CACHE_TXT.mkdir(parents=True, exist_ok=True)
    f = CACHE_TXT / f"{pk}.txt"
    if modo_transcricao() == "local":
        f = CACHE_TXT / f"{pk}.local.txt"
    if f.exists():
        return f.read_text(encoding="utf-8")
    arq = WA / "Message" / rel if rel else None
    if not arq or not arq.exists():
        return None
    if tipo == VIDEO:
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
    """Extrai n quadros do vídeo para a pasta de cache e devolve os caminhos."""
    pasta = CACHE_FRAMES / str(pk)
    if pasta.exists() and any(pasta.iterdir()):
        return sorted(str(p) for p in pasta.iterdir())
    arq = WA / "Message" / rel if rel else None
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


# ── comandos ──────────────────────────────────────────────────────────────────

def cmd_chats(a):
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


def cmd_modelo(a):
    """Baixa um modelo do whisper.cpp para modelos/ ao lado do script."""
    nome = a.nome
    if nome not in MODELOS_MB:
        sys.exit(f"modelo desconhecido: {nome}. Opções: {', '.join(MODELOS_MB)}")
    MODELOS.mkdir(parents=True, exist_ok=True)
    destino = MODELOS / f"ggml-{nome}.bin"
    if destino.exists():
        return print(f"já existe: {destino}")
    print(f"baixando ggml-{nome}.bin (~{MODELOS_MB[nome]} MB) para {MODELOS} ...")
    tmp = destino.with_suffix(".part")
    def prog(bl, bs, tot):
        if tot > 0 and bl % 200 == 0:
            print(f"\r  {min(bl * bs, tot) / 1e6:6.0f} / {tot / 1e6:.0f} MB", end="", flush=True)
    urllib.request.urlretrieve(MODELOS_URL.format(nome), tmp, prog)
    tmp.rename(destino)
    print(f"\npronto: {destino}")
    if not whisper_cli():
        print("falta o programa: brew install whisper-cpp ffmpeg")


def cmd_doctor(_a):
    ok = lambda b: "OK " if b else "FALTA"
    app = Path("/Applications/WhatsApp.app").exists()
    print(f"{ok(app)} WhatsApp Desktop em /Applications")
    print(f"{ok(DB.exists())} banco do WhatsApp Desktop ({DB})")
    if DB.exists():
        try:
            c = conectar()
            n, ult = c.execute("select count(*), max(ZMESSAGEDATE) from ZWAMESSAGE").fetchone()
            print(f"OK  leitura do banco: {n} mensagens, última em {fmt(ult) if ult else '-'}")
        except SystemExit as e:
            print(f"FALTA {e}")
    print(f"{ok(chave('openai_api_key'))} openai_api_key   {ok(chave('gemini_api_key'))} gemini_api_key   "
          f"(em {CONFIG} ou variável de ambiente)")
    m = modelo_local()
    print(f"{ok(whisper_cli())} whisper-cli (local: brew install whisper-cpp)   {ok(m)} modelo local"
          f"{' ' + m.name if m else ' (python3 zap.py modelo small)'}")
    print(f"{ok(shutil.which('ffmpeg'))} ffmpeg (vídeo e transcrição local: brew install ffmpeg)")
    modo = modo_transcricao()
    print(f"{ok(modo)} transcrição de áudio: {modo or 'nenhuma configurada (texto funciona; áudio fica sem transcrever)'}")
    rodando = subprocess.run(["pgrep", "-x", "WhatsApp"], capture_output=True).returncode == 0
    print(f"{ok(rodando)} WhatsApp Desktop aberto agora (precisa estar aberto para o banco se atualizar)")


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

    mo = sub.add_parser("modelo", help="baixa um modelo do whisper.cpp para transcrição local")
    mo.add_argument("nome", nargs="?", default="small", help="tiny, base, small (padrão), medium, large-v3-turbo")
    mo.set_defaults(f=cmd_modelo)

    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
