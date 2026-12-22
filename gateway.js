/**
 * gateway.js — grava o WhatsApp em messages.jsonl, SÓ LEITURA, via Baileys.
 *
 * Para Windows, ou Mac sem WhatsApp Desktop. Conecta como "dispositivo vinculado" (igual ao WhatsApp Web),
 * pede o QR uma vez, e daí em diante grava cada mensagem (e o histórico que o celular manda no pareamento)
 * numa linha JSON. Mídia (áudio, foto, vídeo, documento) vai para media/. O zap.py lê tudo isso.
 *
 * Não existe nenhuma função de envio neste arquivo. Não marca como lida. Não aparece "online".
 *
 *   node gateway.js            (primeira vez em primeiro plano, para ver o QR; depois em segundo plano)
 */
const fs = require("fs");
const path = require("path");
const { exec } = require("child_process");
const pino = require("pino");
const qrcodeTerminal = require("qrcode-terminal");
const QRCode = require("qrcode");
const {
  default: makeWASocket,
  useMultiFileAuthState,
  DisconnectReason,
  fetchLatestBaileysVersion,
  fetchLatestWaWebVersion,
  downloadMediaMessage,
} = require("@whiskeysockets/baileys");

const BASE = __dirname;
const AUTH = path.join(BASE, "auth");
const MEDIA = path.join(BASE, "media");
const JSONL = path.join(BASE, "messages.jsonl");
const NOMES = path.join(BASE, "nomes.json");
const QR_PNG = path.join(BASE, "qr.png");
const LOG = path.join(BASE, "gateway.log");
const MAX_MEDIA = 50 * 1024 * 1024;

let config = {};
try { config = JSON.parse(fs.readFileSync(path.join(BASE, "config.json"), "utf8")); } catch (_) {}
const HISTORICO = config.historico !== false; // pede ao celular o histórico no pareamento

fs.mkdirSync(MEDIA, { recursive: true });
const logger = pino({ level: "silent" });

function log(...a) {
  const d = new Date(), z = (n) => String(n).padStart(2, "0");
  const linha = `[${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}:${z(d.getSeconds())}] ${a.join(" ")}`;
  console.log(linha);
  try { fs.appendFileSync(LOG, linha + "\n"); } catch (_) {}
}

// ── nomes (jid → nome) ───────────────────────────────────────────────────────
const nomes = new Map();
try { for (const [k, v] of Object.entries(JSON.parse(fs.readFileSync(NOMES, "utf8")))) nomes.set(k, v); } catch (_) {}
let salvarNomesTimer = null;
function aprenderNome(jid, nome) {
  if (!jid || !nome || nomes.get(jid) === nome) return;
  nomes.set(jid, nome);
  clearTimeout(salvarNomesTimer);
  salvarNomesTimer = setTimeout(() => {
    try { fs.writeFileSync(NOMES, JSON.stringify(Object.fromEntries(nomes), null, 1)); } catch (_) {}
  }, 2000);
}
const aprenderContatos = (cs) => cs.forEach((c) => {
  const nome = c.name || c.notify || c.verifiedName;
  if (!nome) return;
  aprenderNome(c.id, nome);
  if (c.lid) aprenderNome(c.lid, nome);
});

// ── ids já gravados (evita duplicar ao reconectar) ──────────────────────────
const vistos = new Set();
try {
  const linhas = fs.readFileSync(JSONL, "utf8").split("\n");
  for (const l of linhas.slice(-20000)) {
    if (!l) continue;
    try { vistos.add(JSON.parse(l).id); } catch (_) {}
  }
} catch (_) {}

// ── conteúdo da mensagem ────────────────────────────────────────────────────
function desembrulhar(m) {
  let msg = m;
  for (let i = 0; i < 4 && msg; i++) {
    const w = msg.ephemeralMessage || msg.viewOnceMessage || msg.viewOnceMessageV2 ||
      msg.viewOnceMessageV2Extension || msg.documentWithCaptionMessage || msg.editedMessage;
    if (!w) break;
    msg = w.message;
  }
  return msg || m;
}

function classificar(msg) {
  if (msg.conversation) return { tipo: "texto", texto: msg.conversation };
  if (msg.extendedTextMessage) return { tipo: "texto", texto: msg.extendedTextMessage.text || "" };
  if (msg.audioMessage) return { tipo: "audio", texto: "", midia: msg.audioMessage, ext: "ogg", dur: msg.audioMessage.seconds };
  if (msg.imageMessage) return { tipo: "imagem", texto: msg.imageMessage.caption || "", midia: msg.imageMessage, ext: "jpg" };
  if (msg.videoMessage) return { tipo: "video", texto: msg.videoMessage.caption || "", midia: msg.videoMessage, ext: "mp4", dur: msg.videoMessage.seconds };
  if (msg.documentMessage) {
    const nome = msg.documentMessage.fileName || "documento";
    const ext = (nome.split(".").pop() || "bin").replace(/[^a-zA-Z0-9]/g, "").slice(0, 6) || "bin";
    return { tipo: "documento", texto: nome, midia: msg.documentMessage, ext };
  }
  if (msg.stickerMessage) return { tipo: "figurinha", texto: "" };
  if (msg.reactionMessage) return { tipo: "reacao", texto: msg.reactionMessage.text || "" };
  if (msg.contactMessage) return { tipo: "contato", texto: msg.contactMessage.displayName || "" };
  if (msg.locationMessage) return { tipo: "localizacao", texto: `${msg.locationMessage.degreesLatitude},${msg.locationMessage.degreesLongitude}` };
  if (msg.pollCreationMessage || msg.pollCreationMessageV3) return { tipo: "enquete", texto: (msg.pollCreationMessage || msg.pollCreationMessageV3).name || "" };
  if (msg.protocolMessage || msg.senderKeyDistributionMessage) return null; // sistema
  return { tipo: "outro", texto: "" };
}

async function baixar(m, info, sock) {
  if (!info.midia) return null;
  if (info.midia.fileLength && Number(info.midia.fileLength) > MAX_MEDIA) return null;
  const nome = `${Date.now()}_${String(m.key.id).replace(/[^a-zA-Z0-9]/g, "")}.${info.ext}`;
  try {
    const buf = await downloadMediaMessage(m, "buffer", {}, { logger, reuploadRequest: sock.updateMediaMessage });
    if (!buf || buf.length > MAX_MEDIA) return null;
    fs.writeFileSync(path.join(MEDIA, nome), buf);
    return `media/${nome}`;
  } catch (e) {
    return null; // mídia antiga do histórico costuma não estar mais disponível
  }
}

function gravar(reg) {
  fs.appendFileSync(JSONL, JSON.stringify(reg) + "\n");
}

async function processar(m, sock, historico) {
  if (!m.message || !m.key?.remoteJid) return false;
  const chat = m.key.remoteJid;
  if (chat === "status@broadcast") return false;
  if (vistos.has(m.key.id)) return false;
  const msg = desembrulhar(m.message);
  const info = classificar(msg);
  if (!info) return false;
  const grupo = chat.endsWith("@g.us");
  const de = m.key.fromMe ? "eu" : (m.key.participant || chat);
  if (m.pushName && !m.key.fromMe) aprenderNome(m.key.participant || chat, m.pushName);
  const arquivo = historico ? null : await baixar(m, info, sock);
  const ts = Number(m.messageTimestamp?.low ?? m.messageTimestamp ?? Math.floor(Date.now() / 1000));
  vistos.add(m.key.id);
  gravar({
    id: m.key.id, ts, chat, grupo, de, eu: !!m.key.fromMe,
    de_nome: m.key.fromMe ? null : (m.pushName || nomes.get(m.key.participant || chat) || null),
    chat_nome: nomes.get(chat) || null,
    tipo: info.tipo, texto: info.texto || "", arquivo, dur: info.dur || null,
    ...(historico && { historico: true }),
  });
  return true;
}

// ── versão anunciada (a gravada no Baileys envelhece e o WhatsApp recusa com 405) ──
async function versaoDoWhatsApp() {
  try {
    if (typeof fetchLatestWaWebVersion === "function") {
      const r = await fetchLatestWaWebVersion({});
      if (r && Array.isArray(r.version) && !r.error) return r.version;
    }
  } catch (_) {}
  return (await fetchLatestBaileysVersion()).version;
}

let falhas = 0;
async function conectar() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH);
  const version = await versaoDoWhatsApp();
  const sock = makeWASocket({
    version,
    auth: state,
    logger,
    printQRInTerminal: false,
    browser: ["zap-claude", "Chrome", "1.0.0"],
    markOnlineOnConnect: false,          // senão o celular para de notificar
    syncFullHistory: HISTORICO,
  });

  sock.ev.on("creds.update", saveCreds);
  sock.ev.on("contacts.upsert", aprenderContatos);
  sock.ev.on("contacts.update", aprenderContatos);
  sock.ev.on("groups.upsert", (gs) => gs.forEach((g) => g.subject && aprenderNome(g.id, g.subject)));
  sock.ev.on("groups.update", (gs) => gs.forEach((g) => g.subject && aprenderNome(g.id, g.subject)));

  sock.ev.on("connection.update", async ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      console.log("\n==== Escaneie com o WhatsApp do celular: Dispositivos conectados > Conectar dispositivo ====\n");
      qrcodeTerminal.generate(qr, { small: true });
      try {
        await QRCode.toFile(QR_PNG, qr, { width: 420, margin: 2 });
        log(`QR também salvo em ${QR_PNG} (abra a imagem se o do terminal estiver ilegível)`);
        if (process.platform === "win32") exec(`start "" "${QR_PNG}"`);
        else if (process.platform === "darwin") exec(`open "${QR_PNG}"`);
      } catch (e) { log(`qr.png falhou: ${e.message}`); }
    }
    if (connection === "open") {
      falhas = 0;
      try { fs.unlinkSync(QR_PNG); } catch (_) {}
      log(`CONECTADO como ${sock.user?.id?.split(":")[0] || "?"}. Gravando em ${JSONL}`);
      try {
        const gs = await sock.groupFetchAllParticipating();
        for (const g of Object.values(gs)) aprenderNome(g.id, g.subject);
        log(`${Object.keys(gs).length} grupos conhecidos`);
      } catch (e) { log(`grupos: ${e.message}`); }
    }
    if (connection === "close") {
      const code = lastDisconnect?.error?.output?.statusCode;
      if (code === DisconnectReason.loggedOut) {
        log("DESCONECTADO pelo celular (logged out). Apague a pasta auth/ e rode de novo para parear.");
        process.exit(1);
      }
      const espera = Math.min(3000 * 2 ** Math.min(falhas++, 10), 5 * 60 * 1000);
      log(`conexão caiu (${code}); nova tentativa em ${Math.round(espera / 1000)} s`);
      setTimeout(conectar, espera);
    }
  });

  sock.ev.on("messaging-history.set", async ({ messages = [], contacts = [], progress }) => {
    aprenderContatos(contacts);
    let n = 0;
    for (const m of messages) if (await processar(m, sock, true)) n++;
    log(`histórico: ${messages.length} recebidas, ${n} gravadas (progresso ${progress ?? "?"}%)`);
  });

  sock.ev.on("messages.upsert", async ({ messages }) => {
    for (const m of messages) {
      try {
        if (await processar(m, sock, false)) {
          const r = JSON.parse(fs.readFileSync(JSONL, "utf8").trim().split("\n").pop());
          log(`${r.grupo ? "grupo" : "chat"} ${r.chat_nome || r.chat.split("@")[0].slice(0, 6) + "…"}: [${r.tipo}] ${r.texto.slice(0, 60)}`);
        }
      } catch (e) { log(`erro ao gravar: ${e.message}`); }
    }
  });
}

log(`zap-claude gateway iniciando (histórico=${HISTORICO}, só leitura)`);
conectar().catch((e) => { log(`falha ao iniciar: ${e.message}`); process.exit(1); });
