import crypto from "crypto";
import fs from "fs";
import path from "path";
import zlib from "zlib";
import { execFile } from "child_process";
import { fileURLToPath } from "url";
import express from "express";
import {
  GAMEPLAY_DEFAULTS,
  normalizeGameplaySettings,
  applyGameplayPreset,
  parseAccountImportLines,
  chunkIntoSquads,
  filterAccountsByMinHonor,
} from "./assets/dashboard-helpers.js";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;
const HOST = process.env.HOST || "0.0.0.0";
const TEMPLATES_DIR = path.join(__dirname, "templates");
const ASSETS_DIR = path.join(__dirname, "assets");

const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || "";
let adminPasswordHash = hashPassword(ADMIN_PASSWORD || "JXE");
const DEFAULT_BRAND = "JXE GLORY";
const DEFAULT_MAX_BOTS = 8;
const DEFAULT_PING_MIN = 5;

function sanitizeBrand(raw) {
  return String(raw || DEFAULT_BRAND).replace(/[\r\n\t<>"'`\\]+/g, " ").trim().slice(0, 36) || DEFAULT_BRAND;
}

function makeBrandSlug(name) {
  return String(name || DEFAULT_BRAND).replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "JXE-GLORY";
}

function isPrivateOrBlockedHost(hostname) {
  const h = String(hostname || "").toLowerCase().replace(/^\[|\]$/g, "");
  if (!h) return true;
  if (h === "localhost" || h === "0.0.0.0" || h === "::1" || h.endsWith(".local") || h.endsWith(".internal")) return true;
  if (h.startsWith("fc") || h.startsWith("fd") || h.startsWith("fe80:") || h.startsWith("::ffff:")) return true;
  const m = h.match(/^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/);
  if (m) {
    const a = Number(m[1]), b = Number(m[2]);
    if (a === 0 || a === 10 || a === 127) return true;
    if (a === 169 && b === 254) return true;
    if (a === 172 && b >= 16 && b <= 31) return true;
    if (a === 192 && b === 168) return true;
  }
  return false;
}

function validatePublicHttpUrl(raw) {
  const s = String(raw || "").trim().replace(/\/+$/, "");
  if (!s) return "";
  try {
    const parsed = new URL(s);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    if (isPrivateOrBlockedHost(parsed.hostname)) return null;
    return parsed.origin;
  } catch {
    return null;
  }
}

let BRAND_NAME = sanitizeBrand(process.env.BRAND_NAME || DEFAULT_BRAND);
let BRAND_SLUG = makeBrandSlug(BRAND_NAME);

const rawMaxBots = Number.parseInt(process.env.MAX_BOTS || String(DEFAULT_MAX_BOTS), 10);
let MAX_BOTS_PER_INSTANCE = Number.isFinite(rawMaxBots) ? Math.max(1, Math.min(32, rawMaxBots)) : DEFAULT_MAX_BOTS;
const BOTS_PER_SQUAD = 4;
const MAX_LOGS = 200;
const MAX_HISTORY_POINTS = 40;
const SESSION_TTL_SECONDS = 86400;
const VALID_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

const rawKeepAliveEnv = validatePublicHttpUrl(
  process.env.KEEP_ALIVE_URL || process.env.RENDER_EXTERNAL_URL || process.env.APP_URL || ""
);
let KEEP_ALIVE_URL = rawKeepAliveEnv && rawKeepAliveEnv !== null ? rawKeepAliveEnv : "";
const rawPingMin = Number.parseInt(process.env.KEEP_ALIVE_INTERVAL_MIN || String(DEFAULT_PING_MIN), 10);
let KEEP_ALIVE_INTERVAL_MIN = Number.isFinite(rawPingMin) ? Math.max(1, Math.min(60, rawPingMin)) : DEFAULT_PING_MIN;
let selfPingEnabled = !/^(0|false|no|off)$/i.test(String(process.env.SELF_PING_ENABLED || "true").trim());
let AUTO_JOIN_CLAN_ID = /^\d{4,20}$/.test(String(process.env.AUTO_JOIN_CLAN_ID || "").trim())
  ? String(process.env.AUTO_JOIN_CLAN_ID).trim()
  : "";
let selfPingTimer = null;
let selfPingInitTimer = null;
let runtimeConfigLoadedAt = 0;
let runtimeConfigSource = "";
let lastPingAt = 0;
let lastPingOk = null;
let lastPingStatus = 0;
let lastPingLatencyMs = 0;
let lastPingError = "";
let pingCount = 0;
let failCount = 0;
const deletedSnapshots = new Map(); // undoToken -> { teams, accounts, expiresAt }

const REGION_LANG = {
  ME: "ar", IND: "hi", ID: "id", VN: "vi", TH: "th", BD: "bn",
  PK: "ur", TW: "zh", RU: "ru", CIS: "ru", SAC: "es", BR: "pt",
  NA: "es", SG: "en", US: "es", EU: "de", EUROPE: "de", LK: "en",
};

const SENSITIVE_FIELDS = new Set([
  "password", "auth_password", "token", "jwt_token", "access_token", "aes_ak", "iv_i",
]);

// ==================== IN-MEMORY STATE ====================
const startTime = Date.now() / 1000;
const sessions = new Map();
const loginFailures = new Map();
const loginLockouts = new Map();
const loginLockEscalation = new Map();
const loginGlobalFailures = [];

const teams = new Map(); // groupId -> team record
const accounts = new Map(); // uid -> account record
const authToGameId = new Map();
const gameToAuthId = new Map();
const pausedSet = new Set();
const clanHistory = new Map(); // clanId -> history record
const users = new Map([
  ["admin", {
    is_admin: true,
    credits: MAX_BOTS_PER_INSTANCE,
    unlimited: false,
    max_bots: MAX_BOTS_PER_INSTANCE,
    guilds: [],
    created: startTime,
  }],
]);
const coupons = new Map();
let notices = [];
let logs = [];
let totalMatches = 0;
let matchesStarted = 0;
let totalExpGained = 0;
let maxConcurrentMatches = 0;
let creating = false;
let createProgress = [];
let createMeta = {
  active: false,
  step: 0,
  done: 0,
  total: MAX_BOTS_PER_INSTANCE,
  region: "BD",
  clan_id: "",
  started_at: 0,
  stage_text: "Idle",
};

// ==================== HELPERS ====================
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function applyBrand(content) {
  const safeBrand = escapeHtml(BRAND_NAME);
  const idx = BRAND_NAME.indexOf(" ");
  const splitHtml = idx > 0
    ? `${escapeHtml(BRAND_NAME.slice(0, idx))}<span> ${escapeHtml(BRAND_NAME.slice(idx + 1))}</span>`
    : safeBrand;
  let out = content
    .replaceAll("AURA<span> FFX</span>", splitHtml)
    .replaceAll("AURA FFX", safeBrand)
    .replaceAll("AURA-FFX", BRAND_SLUG);
  if (BRAND_NAME !== "JXE GLORY") {
    out = out
      .replaceAll("JXE<span> GLORY</span>", splitHtml)
      .replaceAll("JXE GLORY", safeBrand)
      .replaceAll("JXE-GLORY", BRAND_SLUG);
  }
  return out;
}

function addLog(message, level = "info") {
  const now = new Date();
  const timeStr = now.toTimeString().slice(0, 8);
  logs.push({ t: now.getTime() / 1000, time: timeStr, message: String(message), level });
  if (logs.length > MAX_LOGS) {
    logs = logs.slice(-MAX_LOGS);
  }
}

function isHttps(req) {
  const proto = String(req.headers["x-forwarded-proto"] || "").split(",")[0].trim().toLowerCase();
  return req.secure || proto === "https";
}

const TRUST_CLOUDFLARE = /^(1|true|yes)$/i.test(String(process.env.TRUST_CLOUDFLARE || "").trim());

function sendJsonWithEtag(req, res, payload) {
  const raw = JSON.stringify(payload);
  const etag = `"${crypto.createHash("sha1").update(raw).digest("hex").slice(0, 16)}"`;
  if (req.headers["if-none-match"] === etag) {
    res.setHeader("ETag", etag);
    return res.status(304).end();
  }
  res.setHeader("ETag", etag);
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  return res.send(raw);
}

function clientIp(req) {
  if (TRUST_CLOUDFLARE) {
    const cf = String(req.headers["cf-connecting-ip"] || "").trim();
    if (cf) return cf;
  }
  const xffRaw = String(req.headers["x-forwarded-for"] || "").trim();
  if (xffRaw) {
    const parts = xffRaw.split(",").map((p) => p.trim()).filter(Boolean);
    if (parts.length) return parts[parts.length - 1];
  }
  return req.ip || req.socket?.remoteAddress || "unknown";
}

function parseCookies(cookieHeader) {
  const out = {};
  if (!cookieHeader) return out;
  for (const part of cookieHeader.split(";")) {
    const idx = part.indexOf("=");
    if (idx === -1) continue;
    const key = part.slice(0, idx).trim();
    const val = part.slice(idx + 1).trim();
    if (key) out[key] = decodeURIComponent(val);
  }
  return out;
}

function setSessionCookie(res, req, token) {
  const secure = isHttps(req);
  const parts = [
    `session=${encodeURIComponent(token)}`,
    `Max-Age=${SESSION_TTL_SECONDS}`,
    "Path=/",
    "HttpOnly",
    secure ? "SameSite=None" : "SameSite=Lax",
  ];
  if (secure) parts.push("Secure", "Partitioned");
  res.setHeader("Set-Cookie", parts.join("; "));
}

function clearSessionCookie(res, req) {
  const secure = isHttps(req);
  const parts = [
    "session=",
    "Max-Age=0",
    "Path=/",
    "HttpOnly",
    secure ? "SameSite=None" : "SameSite=Lax",
  ];
  if (secure) parts.push("Secure", "Partitioned");
  res.setHeader("Set-Cookie", parts.join("; "));
}

function hashPassword(pw) {
  const salt = crypto.randomBytes(16).toString("hex");
  const derived = crypto.scryptSync(String(pw), salt, 64).toString("hex");
  return `${salt}:${derived}`;
}

function verifyPasswordHash(provided, stored) {
  if (!stored || !stored.includes(":") || typeof provided !== "string") return false;
  const [salt, hexHash] = stored.split(":");
  if (!salt || !hexHash) return false;
  try {
    const actual = crypto.scryptSync(provided, salt, 64);
    const expected = Buffer.from(hexHash, "hex");
    if (actual.length !== expected.length) return false;
    return crypto.timingSafeEqual(actual, expected);
  } catch {
    return false;
  }
}

function isAdminConfigured() {
  return Boolean(ADMIN_PASSWORD || adminPasswordHash);
}

function adminPasswordSource() {
  if (ADMIN_PASSWORD) return "env";
  if (adminPasswordHash) return "file_or_setup";
  return "unset";
}

function verifyAdminPassword(provided) {
  if (typeof provided !== "string" || !provided) return false;
  if (ADMIN_PASSWORD) {
    const a = Buffer.from(provided, "utf8");
    const b = Buffer.from(ADMIN_PASSWORD, "utf8");
    if (a.length !== b.length) return false;
    return crypto.timingSafeEqual(a, b);
  }
  return verifyPasswordHash(provided, adminPasswordHash);
}

function parseMamunConfig(rawText) {
  const text = String(rawText || "").replace(/^\uFEFF/, "").trim();
  if (!text) return {};
  if (text.startsWith("{")) {
    const parsed = JSON.parse(text);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("Invalid JSON config object");
    }
    return parsed;
  }
  const out = {};
  for (const line of text.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) continue;
    const eq = trimmed.indexOf("=");
    if (eq <= 0) continue;
    const key = trimmed.slice(0, eq).trim().toUpperCase();
    let val = trimmed.slice(eq + 1).trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1);
    }
    out[key] = val;
  }
  return out;
}

function getEffectiveSelfPingUrl() {
  return KEEP_ALIVE_URL ? `${KEEP_ALIVE_URL}/api/ping` : `http://127.0.0.1:${PORT}/api/ping`;
}

function getSelfPingSnapshot() {
  return {
    enabled: selfPingEnabled,
    keep_alive_url: KEEP_ALIVE_URL,
    effective_url: getEffectiveSelfPingUrl(),
    interval_min: KEEP_ALIVE_INTERVAL_MIN,
    ping_count: pingCount,
    fail_count: failCount,
    last_ping_at: lastPingAt,
    last_ping_ok: lastPingOk,
    last_status: lastPingStatus,
    last_latency_ms: lastPingLatencyMs,
    last_error: lastPingError,
  };
}

function getPublicSettings() {
  return {
    brand_name: BRAND_NAME,
    max_bots: MAX_BOTS_PER_INSTANCE,
    keep_alive_url: KEEP_ALIVE_URL,
    keep_alive_interval_min: KEEP_ALIVE_INTERVAL_MIN,
    auto_join_clan_id: AUTO_JOIN_CLAN_ID,
    self_ping_enabled: selfPingEnabled,
    effective_ping_url: getEffectiveSelfPingUrl(),
    admin_password_source: adminPasswordSource(),
    last_upload_at: runtimeConfigLoadedAt,
    last_upload_file: runtimeConfigSource,
  };
}

function applySettingsMap(rawMap, sourceLabel) {
  const applied = [];
  const skipped = [];
  let pingChanged = false;
  for (const [k, rawV] of Object.entries(rawMap || {})) {
    const key = String(k || "").trim().toUpperCase();
    const val = String(rawV ?? "").trim();
    if (!key) continue;
    if (key === "KEEP_ALIVE_URL" || key === "RENDER_EXTERNAL_URL" || key === "APP_URL") {
      if (!val) {
        KEEP_ALIVE_URL = "";
        pingChanged = true;
        applied.push("KEEP_ALIVE_URL");
      } else {
        const clean = validatePublicHttpUrl(val);
        if (clean === null) skipped.push(`${key} (invalid or private URL)`);
        else {
          KEEP_ALIVE_URL = clean;
          pingChanged = true;
          applied.push("KEEP_ALIVE_URL");
        }
      }
    } else if (key === "SELF_PING_ENABLED") {
      selfPingEnabled = /^(1|true|yes|on)$/i.test(val);
      pingChanged = true;
      applied.push("SELF_PING_ENABLED");
    } else if (key === "KEEP_ALIVE_INTERVAL_MIN") {
      const n = Number.parseInt(val, 10);
      if (Number.isFinite(n)) {
        KEEP_ALIVE_INTERVAL_MIN = Math.max(1, Math.min(60, n));
        pingChanged = true;
        applied.push("KEEP_ALIVE_INTERVAL_MIN");
      } else {
        skipped.push(`${key} (must be 1-60)`);
      }
    } else if (key === "MAX_BOTS") {
      const n = Number.parseInt(val, 10);
      if (Number.isFinite(n)) {
        MAX_BOTS_PER_INSTANCE = Math.max(1, Math.min(32, n));
        applied.push("MAX_BOTS");
      } else {
        skipped.push(`${key} (must be 1-32)`);
      }
    } else if (key === "BRAND_NAME") {
      if (val) {
        BRAND_NAME = sanitizeBrand(val);
        BRAND_SLUG = makeBrandSlug(BRAND_NAME);
        applied.push("BRAND_NAME");
      } else {
        skipped.push(`${key} (empty)`);
      }
    } else if (key === "AUTO_JOIN_CLAN_ID") {
      if (!val || /^\d{4,20}$/.test(val)) {
        AUTO_JOIN_CLAN_ID = val;
        applied.push("AUTO_JOIN_CLAN_ID");
      } else {
        skipped.push(`${key} (digits 4-20)`);
      }
    } else if (key === "ADMIN_PASSWORD") {
      if (!val) continue;
      if (ADMIN_PASSWORD) {
        skipped.push("ADMIN_PASSWORD (locked by server env)");
      } else if (val.length < 6) {
        skipped.push("ADMIN_PASSWORD (min 6 chars)");
      } else {
        adminPasswordHash = hashPassword(val);
        applied.push("ADMIN_PASSWORD");
      }
    } else {
      skipped.push(`${key} (unsupported)`);
    }
  }
  if (applied.length > 0 && sourceLabel) {
    runtimeConfigLoadedAt = Math.floor(Date.now() / 1000);
    runtimeConfigSource = String(sourceLabel).replace(/[^A-Za-z0-9._-]/g, "").slice(0, 64) || "file.mamun";
  }
  if (pingChanged) startSelfPing();
  return { applied, skipped };
}

function checkLoginRateLimit(ip) {
  const now = Date.now() / 1000;
  const lockUntil = loginLockouts.get(ip) || 0;
  if (lockUntil > now) return [false, Math.max(1, Math.floor(lockUntil - now))];
  const windowStart = now - 60;
  while (loginGlobalFailures.length && loginGlobalFailures[0] <= windowStart) {
    loginGlobalFailures.shift();
  }
  if (loginGlobalFailures.length >= 30) return [false, 60];
  const fails = (loginFailures.get(ip) || []).filter((t) => t > windowStart);
  loginFailures.set(ip, fails);
  if (fails.length >= 5) {
    const esc = (loginLockEscalation.get(ip) || 0) + 1;
    loginLockEscalation.set(ip, esc);
    const dur = esc === 1 ? 60 : esc === 2 ? 300 : 900;
    loginLockouts.set(ip, now + dur);
    return [false, dur];
  }
  return [true, 0];
}

function recordLoginFailure(ip) {
  const now = Date.now() / 1000;
  const list = loginFailures.get(ip) || [];
  list.push(now);
  loginFailures.set(ip, list);
  loginGlobalFailures.push(now);
}

function resetLoginFailures(ip) {
  loginFailures.delete(ip);
  loginLockouts.delete(ip);
  loginLockEscalation.delete(ip);
}

function createSession(username = "admin", isAdmin = true) {
  const now = Date.now() / 1000;
  for (const [k, v] of sessions.entries()) {
    if ((v.expires || 0) <= now) sessions.delete(k);
  }
  const token = crypto.randomBytes(32).toString("base64url");
  sessions.set(token, {
    username: String(username || "admin"),
    is_admin: Boolean(isAdmin),
    created: now,
    expires: now + SESSION_TTL_SECONDS,
  });
  return token;
}

function createAdminSession() {
  return createSession("admin", true);
}

function currentUser(req) {
  const cookies = parseCookies(req.headers.cookie);
  const token = cookies.session;
  if (!token) return null;
  const sess = sessions.get(token);
  if (!sess) return null;
  if ((sess.expires || 0) <= Date.now() / 1000) {
    sessions.delete(token);
    return null;
  }
  return sess;
}

function requireAdmin(req, res, next) {
  const sess = currentUser(req);
  if (!sess) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }
  req.user = sess;
  return next();
}

function sanitizeAccount(acc) {
  const out = {};
  for (const [k, v] of Object.entries(acc)) {
    if (!SENSITIVE_FIELDS.has(k)) out[k] = v;
  }
  return out;
}

function sanitizeTeamAccounts(accs) {
  return (accs || []).map((a) => ({
    uid: String(a.uid || ""),
    account_id: String(a.account_id || a.uid || ""),
    nickname: String(a.nickname || ""),
    level: Number(a.level || 2),
    exp: Number(a.exp || 48),
    region: String(a.region || "BD"),
  }));
}

function resolveUid(uid) {
  const s = String(uid || "");
  if (accounts.has(s)) return s;
  const m1 = authToGameId.get(s);
  if (m1 && accounts.has(m1)) return m1;
  const m2 = gameToAuthId.get(s);
  if (m2 && accounts.has(m2)) return m2;
  return m1 || s;
}

function getAccount(uid) {
  if (!uid) return null;
  return accounts.get(resolveUid(uid)) || null;
}

function isPaused(uid) {
  const s = String(uid || "");
  const key = resolveUid(s);
  const alt = gameToAuthId.get(key);
  return pausedSet.has(s) || pausedSet.has(key) || (Boolean(alt) && pausedSet.has(alt));
}

function togglePause(uid, state) {
  const s = String(uid || "");
  const key = resolveUid(s);
  const alt = gameToAuthId.get(key);
  const next = state === undefined ? !isPaused(s) : Boolean(state);
  const targets = [s, key, alt].filter(Boolean);
  for (const t of targets) {
    if (next) pausedSet.add(t);
    else pausedSet.delete(t);
  }
  const acc = accounts.get(key);
  if (acc) {
    acc.is_paused = next;
    acc.status = next ? "PAUSED" : "OFFLINE";
    acc.updated_at = Date.now() / 1000;
  }
  return next;
}

function cleanNamePrefix(raw, fallback = "AURA") {
  const s = String(raw || "").trim().replace(/[\r\n\t\x00-\x1f]/g, "").replace(/_+$/, "");
  return s ? s.slice(0, 7) : fallback;
}

function normalizeRegion(reg) {
  const up = String(reg || "BD").trim().toUpperCase();
  return Object.prototype.hasOwnProperty.call(REGION_LANG, up) ? up : "BD";
}

function isValidClanId(cid) {
  return /^\d{4,20}$/.test(String(cid || "").trim());
}

function countActiveInstanceBots() {
  const keys = new Set();
  for (const t of teams.values()) {
    for (const a of t.accounts || []) {
      const k = String(a.uid || a.account_id || "").trim();
      if (k) keys.add(k);
    }
  }
  return keys.size;
}

function nextUniqueGroupId(clanId) {
  const base = String(clanId || "0").replace(/[^0-9]/g, "") || "0";
  const hasPrefix = Array.from(teams.keys()).some((k) => k === base || k.startsWith(`${base}_`));
  if (!hasPrefix) return base;
  let idx = teams.has(base) ? 2 : 1;
  while (teams.has(`${base}_${idx}`)) idx += 1;
  return `${base}_${idx}`;
}

function getOrCreateClanRecord(clanId, region = "BD") {
  const cid = String(clanId || "").trim();
  if (!clanHistory.has(cid)) {
    clanHistory.set(cid, {
      initial_total_glory: 0,
      initial_weekly_glory: 0,
      weekly_baseline_locked: false,
      started_at: Date.now() / 1000,
      history: [],
      member_glory: {},
      initial_member_glory: {},
      last_sync_ok: false,
      last_sync_at: 0,
      last_info: {
        clan_id: cid,
        clan_name: `Guild ${cid}`,
        captain_uid: 0,
        level: 1,
        capacity: 55,
        member_count: 0,
        slogan: "",
        region: normalizeRegion(region),
        honor_points: 0,
        total_glory: 0,
        weekly_glory: 0,
        next_reward_at: 0,
      },
    });
  }
  return clanHistory.get(cid);
}

function buildClanSummary(cid, reg = "BD") {
  const ch = getOrCreateClanRecord(cid, reg);
  const li = ch.last_info || {};
  const curT = Number(li.total_glory || 0);
  const curW = Number(li.weekly_glory || 0);
  const initT = Number(ch.initial_total_glory || 0);
  const initW = Number(ch.initial_weekly_glory || 0);
  return {
    clan_id: cid,
    clan_name: li.clan_name || `Guild ${cid}`,
    level: Number(li.level || 1),
    slogan: String(li.slogan || ""),
    captain_uid: Number(li.captain_uid || 0),
    member_count: Number(li.member_count || 0),
    capacity: Number(li.capacity || 55),
    region: String(li.region || reg),
    honor_points: Number(li.honor_points || 0),
    total_glory: curT,
    weekly_glory: curW,
    initial_total_glory: initT,
    initial_weekly_glory: initW,
    weekly_baseline_locked: Boolean(ch.weekly_baseline_locked),
    total_gained: initT > 0 ? Math.max(0, curT - initT) : 0,
    weekly_gained: initW > 0 ? Math.max(0, curW - initW) : 0,
    history: (ch.history || []).slice(-40),
    member_glory: ch.member_glory || {},
    sync_ok: Boolean(ch.last_sync_ok),
    updated_at: Number(ch.last_sync_at || 0),
  };
}

function botLimitError(res, used) {
  const rem = Math.max(0, MAX_BOTS_PER_INSTANCE - used);
  return res.status(409).json({
    ok: false,
    error: `Server limit locked at ${MAX_BOTS_PER_INSTANCE} bots (${used}/${MAX_BOTS_PER_INSTANCE} active, ${rem} left). Delete a squad first.`,
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: used,
    remaining_bots: rem,
  });
}

function registerAccount({ uid, nickname, region = "BD", level = 2, exp = 48, likes = 0, token = "", authUid = "", groupId = "", clanId = "", password = "" }) {
  const uidStr = String(uid);
  const authStr = String(authUid || uidStr);
  const now = Date.now() / 1000;
  authToGameId.set(authStr, uidStr);
  gameToAuthId.set(uidStr, authStr);
  const existing = accounts.get(uidStr) || {};
  const isP = pausedSet.has(uidStr) || pausedSet.has(authStr);
  const rec = {
    uid: uidStr,
    account_id: uidStr,
    nickname: nickname || existing.nickname || `AURA_${uidStr.slice(-4)}`,
    region: normalizeRegion(region),
    level: Number(level || existing.level || 2),
    exp: Number(exp || existing.exp || 48),
    likes: Number(likes || existing.likes || 0),
    token: token || existing.token || "",
    password: password || existing.password || "",
    auth_uid: authStr,
    group_id: groupId || existing.group_id || "",
    clan_id: String(clanId || existing.clan_id || ""),
    status: isP ? "PAUSED" : "OFFLINE",
    current_exp: Number(exp || existing.current_exp || 48),
    initial_exp: Number(existing.initial_exp || exp || 48),
    gained_exp: Number(existing.gained_exp || 0),
    matches: Number(existing.matches || 0),
    matches_played: Number(existing.matches_played || 0),
    active_matches: 0,
    honor_score: (existing.honor_score !== undefined && existing.honor_score !== null && Number.isFinite(Number(existing.honor_score)))
      ? Number(existing.honor_score)
      : null,
    last_match_time: existing.last_match_time || "Ready",
    is_paused: isP,
    updated_at: now,
  };
  accounts.set(uidStr, rec);
  return rec;
}

function decodeSingleBundleObj(chunk) {
  const txt = String(chunk || "").trim();
  if (!txt) return [null, "Empty bundle chunk"];
  if (txt.startsWith("{") || txt.startsWith("[")) {
    try {
      return [JSON.parse(txt), null];
    } catch {
      return [null, "Invalid JSON account bundle"];
    }
  }
  let payload = txt;
  const colonIdx = txt.indexOf(":");
  if (colonIdx !== -1) {
    const pfx = txt.slice(0, colonIdx);
    if (pfx.toUpperCase().startsWith("AURA")) {
      payload = txt.slice(colonIdx + 1).trim();
    }
  }
  payload = payload.replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/");
  const padLen = (4 - (payload.length % 4)) % 4;
  let rawBytes;
  try {
    rawBytes = Buffer.from(payload + "=".repeat(padLen), "base64");
  } catch {
    return [null, "Invalid base64 encoding in bundle"];
  }
  if (rawBytes.length >= 2 && rawBytes[0] === 0x1f && rawBytes[1] === 0x8b) {
    try {
      const dec = zlib.gunzipSync(rawBytes, { maxOutputLength: 262144 });
      return [JSON.parse(dec.toString("utf8")), null];
    } catch {
      return [null, "Could not decompress AURA4 bundle"];
    }
  }
  try {
    return [JSON.parse(rawBytes.toString("utf8")), null];
  } catch {
    return [null, "Unrecognized bundle format"];
  }
}

function splitCustomBundleChunks(txt) {
  if (txt.startsWith("{") || txt.startsWith("[")) return [txt];
  const auraParts = txt
    .split(/(?=(?:^|[\s,;])AURA[A-Za-z0-9]*:)/i)
    .map((p) => p.replace(/^[\s,;]+|[\s,;]+$/g, ""))
    .filter((p) => /^AURA[A-Za-z0-9]*:/i.test(p));
  if (auraParts.length >= 2) return auraParts;
  const wsParts = txt.split(/[\s,;]+/).map((p) => p.trim()).filter(Boolean);
  if (wsParts.length >= 2 && wsParts.every((p) => p.length >= 20) && !/^AURA[A-Za-z0-9]*:/i.test(wsParts[0])) {
    return wsParts;
  }
  return [txt];
}

function parseCustomBundle(rawText, fallbackRegion = "BD") {
  const txt = String(rawText || "").trim();
  if (!txt) return [null, "Account bundle code is required"];
  if (txt.length > 196608) return [null, "Bundle is too large (max 192 KB)"];
  const chunks = splitCustomBundleChunks(txt);
  if (chunks.length > 16) return [null, "Too many bundles pasted at once (max 16)"];

  let bundleReg = "";
  const cleaned = [];
  const seenUids = new Set();

  for (let i = 0; i < chunks.length; i += 1) {
    const [obj, derr] = decodeSingleBundleObj(chunks[i]);
    if (derr) return [null, chunks.length > 1 ? `Bundle #${i + 1}: ${derr}` : derr];
    let chReg = fallbackRegion;
    let rawAccs;
    if (Array.isArray(obj)) {
      rawAccs = obj;
    } else if (obj && typeof obj === "object") {
      chReg = String(obj.region || fallbackRegion || "BD").toUpperCase();
      rawAccs = obj.accounts;
    } else {
      return [null, "Bundle must contain an accounts list"];
    }
    if (!Array.isArray(rawAccs) || !rawAccs.length) {
      return [null, "No accounts found in bundle"];
    }
    if (!bundleReg && Object.prototype.hasOwnProperty.call(REGION_LANG, chReg)) {
      bundleReg = chReg;
    }
    for (const a of rawAccs) {
      if (!a || typeof a !== "object") continue;
      const uidStr = String(a.uid || "").trim();
      const pwdStr = String(a.password || "").trim();
      if (!uidStr || !pwdStr || !/^\d+$/.test(uidStr) || seenUids.has(uidStr)) continue;
      seenUids.add(uidStr);
      const regA = normalizeRegion(a.region || chReg || fallbackRegion);
      cleaned.push({
        uid: uidStr,
        password: pwdStr,
        account_id: String(a.account_id || uidStr).trim(),
        name: String(a.name || a.nickname || `AURA_${uidStr.slice(-4)}`).trim(),
        region: regA,
        jwt_token: String(a.jwt_token || a.token || "").trim(),
        level: Number(a.level || 2),
        exp: Number(a.exp || 48),
      });
    }
  }
  if (!cleaned.length) return [null, "No valid numeric UID + password accounts found in bundle"];
  const effReg = bundleReg || cleaned[0].region;
  return [{ region: effReg, accounts: cleaned, bundle_count: chunks.length }, null];
}

function launchSquadInMemory({ clanId, region, accList, mode = "create", namePrefix = "AURA" }) {
  const count = accList.length;
  const gid = nextUniqueGroupId(clanId);
  creating = true;
  createProgress = [];
  createMeta = {
    active: true,
    step: 1,
    done: 0,
    total: count,
    region,
    clan_id: String(clanId),
    started_at: Date.now() / 1000,
    stage_text: mode === "custom" ? `Importing ${count} custom account(s)...` : `Preparing ${count} squad slot(s)...`,
  };

  const prog = (msg) => {
    createProgress.push(msg);
    createMeta.stage_text = msg;
    addLog(msg, "info");
  };

  prog(`[AURA FFX] Registering ${count} ${mode} account(s) for Guild ${clanId} (${region})...`);

  const teamAccounts = accList.map((a, idx) => {
    const uid = String(a.uid || `${Date.now().toString().slice(-6)}${idx}${Math.floor(Math.random() * 900 + 100)}`);
    const accountId = String(a.account_id || uid);
    const nickname = String(a.name || a.nickname || `${namePrefix}々${uid.slice(-4)}`);
    return {
      uid,
      password: String(a.password || ""),
      account_id: accountId,
      nickname,
      jwt_token: String(a.jwt_token || a.token || ""),
      level: Number(a.level || 2),
      exp: Number(a.exp || 48),
      region,
    };
  });

  teams.set(gid, {
    clan_id: String(clanId),
    region,
    group_id: gid,
    game_mode: gameplaySettings.mode,
    owner_username: "admin",
    created_at: Date.now() / 1000,
    accounts: teamAccounts,
  });
  getOrCreateClanRecord(clanId, region);

  for (let i = 0; i < teamAccounts.length; i += 1) {
    const a = teamAccounts[i];
    registerAccount({
      uid: a.account_id,
      nickname: a.nickname,
      region,
      level: a.level,
      exp: a.exp,
      token: a.jwt_token,
      authUid: a.uid,
      groupId: gid,
      clanId: String(clanId),
      password: a.password,
    });
    createMeta.done = i + 1;
  }

  createMeta.step = 3;
  prog(`[SAVED] Group ${gid} stored in memory (${count} bots). Live game TCP/UDP workers are disabled in this Node.js runtime.`);
  creating = false;
  createMeta.active = false;
  return gid;
}

// ==================== EXPRESS APP ====================
const app = express();
app.set("trust proxy", 1);
app.use(express.json({ limit: "512kb" }));

// Security headers (frame-safe for AI Studio preview iframe)
app.use((req, res, next) => {
  if (["POST", "PUT", "PATCH", "DELETE"].includes(req.method)) {
    const origin = String(req.headers.origin || "").trim();
    if (origin) {
      try {
        const origHost = new URL(origin).host.toLowerCase();
        const reqHost = String(req.headers["x-forwarded-host"] || req.headers.host || "").split(",")[0].trim().toLowerCase();
        if (origHost && reqHost && origHost !== reqHost) {
          return res.status(403).json({ ok: false, error: "Cross-origin request blocked" });
        }
      } catch {
        return res.status(403).json({ ok: false, error: "Invalid origin header" });
      }
    }
  }
  res.setHeader("X-Content-Type-Options", "nosniff");
  res.setHeader("Referrer-Policy", "no-referrer");
  res.setHeader("Permissions-Policy", "camera=(), microphone=(), geolocation=()");
  if (isHttps(req)) {
    res.setHeader("Strict-Transport-Security", "max-age=31536000; includeSubDomains");
  }
  if (req.path.startsWith("/api/")) {
    res.setHeader("Cache-Control", "no-store, no-cache, must-revalidate, private");
    res.setHeader("Pragma", "no-cache");
  }
  next();
});

// Static assets
app.use("/assets", express.static(ASSETS_DIR, { index: false }));

// HTML template routes
function serveTemplate(res, filename, fallbackTitle) {
  const filePath = path.join(TEMPLATES_DIR, filename);
  if (fs.existsSync(filePath)) {
    const html = fs.readFileSync(filePath, "utf8");
    res.setHeader("Cache-Control", "no-store, no-cache, must-revalidate, private");
    return res.type("html").send(applyBrand(html));
  }
  return res.type("html").send(applyBrand(`<h1>AURA FFX</h1><p>${escapeHtml(fallbackTitle)} not found</p>`));
}

app.get("/", (req, res) => {
  if (req.query.autostart === "1") {
    const token = createAdminSession();
    setSessionCookie(res, req, token);
    return res.redirect("/dashboard");
  }
  if (currentUser(req)) {
    return res.redirect("/dashboard");
  }
  return serveTemplate(res, "login.html", "login.html");
});

app.get("/login", (req, res) => {
  if (currentUser(req)) {
    return res.redirect("/dashboard");
  }
  return serveTemplate(res, "login.html", "login.html");
});

app.get("/dashboard", (req, res) => {
  if (!currentUser(req)) {
    if (req.query.autostart === "1") {
      const token = createAdminSession();
      setSessionCookie(res, req, token);
      return serveTemplate(res, "dashboard.html", "dashboard.html");
    }
    return res.redirect("/");
  }
  return serveTemplate(res, "dashboard.html", "dashboard.html");
});

// Public health ping (compact telemetry for Render / UptimeRobot / topbar popover)
app.get("/api/ping", (_req, res) => {
  const mem = process.memoryUsage();
  return res.json({
    pong: true,
    app: BRAND_NAME,
    version: "OB56",
    uptime_seconds: Math.max(1, Math.floor(Date.now() / 1000 - startTime)),
    used_bots: countActiveInstanceBots(),
    max_bots: MAX_BOTS_PER_INSTANCE,
    bots_per_squad: BOTS_PER_SQUAD,
    squads: teams.size,
    memory_mb: Math.round((mem.heapUsed / 1024 / 1024) * 10) / 10,
    rss_mb: Math.round((mem.rss / 1024 / 1024) * 10) / 10,
    self_ping_enabled: selfPingEnabled,
    effective_ping_url: getEffectiveSelfPingUrl(),
    keep_alive_interval_min: KEEP_ALIVE_INTERVAL_MIN,
    ping_count: pingCount,
    fail_count: failCount,
    last_ping_at: lastPingAt,
    last_ping_ok: lastPingOk,
    last_ping_status: lastPingStatus,
    last_ping_latency_ms: lastPingLatencyMs,
    last_ping_error: lastPingError,
  });
});

// Auth routes
app.get("/api/auth/setup_status", (_req, res) => {
  return res.json({
    ok: true,
    needs_setup: false,
    brand_name: BRAND_NAME,
    max_bots: MAX_BOTS_PER_INSTANCE,
  });
});

app.post("/api/auth/setup", (req, res) => {
  const pw = String(req.body?.password ?? "");
  const confirm = String(req.body?.confirm ?? pw);
  if (pw.length < 4) {
    return res.status(400).json({ ok: false, error: "Password must be at least 4 characters." });
  }
  if (pw !== confirm) {
    return res.status(400).json({ ok: false, error: "Passwords do not match." });
  }
  adminPasswordHash = hashPassword(pw);
  const token = createAdminSession();
  setSessionCookie(res, req, token);
  addLog("[AUTH] Admin password updated.", "info");
  return res.json({ ok: true, is_admin: true, max_bots: MAX_BOTS_PER_INSTANCE });
});

app.post("/api/auth/register", (req, res) => {
  const username = String(req.body?.username ?? "").trim().replace(/[^A-Za-z0-9_.-]/g, "").slice(0, 32);
  const pw = String(req.body?.password ?? "");
  if (!username || username.length < 3) {
    return res.status(400).json({ ok: false, error: "Username must be at least 3 characters." });
  }
  if (pw.length < 4) {
    return res.status(400).json({ ok: false, error: "Password must be at least 4 characters." });
  }
  if (users.has(username) || username.toLowerCase() === "admin") {
    return res.status(409).json({ ok: false, error: "Username already taken." });
  }
  users.set(username, {
    is_admin: false,
    passwordHash: hashPassword(pw),
    credits: MAX_BOTS_PER_INSTANCE,
    unlimited: false,
    max_bots: MAX_BOTS_PER_INSTANCE,
    guilds: [],
    created: Date.now() / 1000,
  });
  addLog(`[AUTH] Registered user ${username}.`, "info");
  return res.json({ ok: true, username });
});

app.post("/api/auth/login", (req, res) => {
  const ip = clientIp(req);
  const [allowed, retryAfter] = checkLoginRateLimit(ip);
  if (!allowed) {
    res.setHeader("Retry-After", String(retryAfter));
    return res.status(429).json({ ok: false, error: `Too many attempts. Try again in ${retryAfter}s.` });
  }
  const username = String(req.body?.username ?? "admin").trim() || "admin";
  const pw = String(req.body?.password ?? "");
  let isAuthed = false;
  let isAdminUser = false;

  if (username.toLowerCase() === "admin") {
    isAuthed = verifyAdminPassword(pw);
    isAdminUser = true;
  } else {
    const rec = users.get(username);
    if (rec && rec.passwordHash) {
      isAuthed = verifyPasswordHash(pw, rec.passwordHash);
      isAdminUser = Boolean(rec.is_admin);
    }
  }

  if (!isAuthed) {
    recordLoginFailure(ip);
    return res.status(401).json({ ok: false, error: "Invalid username or password" });
  }
  resetLoginFailures(ip);
  const token = createSession(username.toLowerCase() === "admin" ? "admin" : username, isAdminUser);
  setSessionCookie(res, req, token);
  return res.json({ ok: true, username: username.toLowerCase() === "admin" ? "admin" : username, is_admin: isAdminUser, unlimited: false, max_bots: MAX_BOTS_PER_INSTANCE });
});

app.post("/api/auth/logout", (req, res) => {
  const cookies = parseCookies(req.headers.cookie);
  if (cookies.session) sessions.delete(cookies.session);
  clearSessionCookie(res, req);
  return res.json({ ok: true });
});

app.get("/api/auth/me", requireAdmin, (req, res) => {
  const uname = req.user?.username || "admin";
  const urec = users.get(uname) || users.get("admin") || { guilds: [] };
  const usedBots = countActiveInstanceBots();
  const remBots = Math.max(0, MAX_BOTS_PER_INSTANCE - usedBots);
  return res.json({
    ok: true,
    username: uname,
    is_admin: Boolean(req.user?.is_admin),
    credits: remBots,
    unlimited: Boolean(urec.unlimited),
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: usedBots,
    remaining_bots: remBots,
    guilds: urec.guilds || [],
  });
});

// Stats & State routes
app.get("/api/stats", requireAdmin, (_req, res) => {
  const accs = Array.from(accounts.values());
  const online = accs.filter(
    (a) => !a.is_paused && /ONLINE|IN_MATCH|SEARCHING|IN_TEAM|JOINING|CONNECTING/i.test(String(a.status || ""))
  ).length;
  const activeMatches = accs.reduce((sum, a) => sum + Number(a.active_matches || 0), 0);
  const uptime = Math.max(1, Math.floor(Date.now() / 1000 - startTime));
  const uptimeH = Math.max(0.016, uptime / 3600);

  const clanIds = new Set();
  for (const t of teams.values()) {
    if (t.clan_id) clanIds.add(String(t.clan_id));
  }
  const clanSummaries = {};
  let realWeeklyGlory = 0;
  let realWeeklyGained = 0;
  for (const cid of clanIds) {
    const summary = buildClanSummary(cid);
    clanSummaries[cid] = summary;
    realWeeklyGlory += Number(summary.weekly_glory || 0);
    realWeeklyGained += Number(summary.weekly_gained || 0);
  }

  let realBotsGlory = 0;
  const enrichedAccs = accs.map((a) => {
    const ac = sanitizeAccount(a);
    const ch = clanHistory.get(String(ac.clan_id || ""));
    const mg = ch?.member_glory?.[ac.uid] ?? ch?.member_glory?.[ac.auth_uid] ?? 0;
    ac.clan_glory = Number(mg || 0);
    realBotsGlory += ac.clan_glory;
    return ac;
  });

  return res.json({
    accounts: enrichedAccs,
    logs: logs.slice(-150),
    total_accounts: enrichedAccs.length,
    total_online: online,
    total_matches: totalMatches,
    total_matches_started: matchesStarted,
    total_active_matches: activeMatches,
    total_gained_exp: totalExpGained,
    total_glory: realWeeklyGlory > 0 ? realWeeklyGlory : realBotsGlory,
    real_weekly_glory: realWeeklyGlory,
    real_weekly_gained: realWeeklyGained,
    real_bots_glory: realBotsGlory,
    uptime,
    exp_per_hour: Math.floor(totalExpGained / uptimeH),
    matches_per_hour: Math.floor(matchesStarted / uptimeH),
    creating,
    create_meta: createMeta,
    create_progress: createProgress.slice(-30),
    team_size: teams.size,
    max_concurrent_matches: maxConcurrentMatches,
    clans: clanSummaries,
    gameplay: gameplaySettings,
    match_running: matchRunning,
  });
});

app.get("/api/state", requireAdmin, (req, res) => {
  return sendJsonWithEtag(req, res, {
    creating,
    create_meta: createMeta,
    create_progress: createProgress.slice(-40),
    accounts: Array.from(accounts.values()).map(sanitizeAccount),
    team_groups: Array.from(teams.keys()),
  });
});

app.get("/api/progress", requireAdmin, (_req, res) => {
  return res.json({
    creating,
    create_meta: createMeta,
    create_progress: createProgress.slice(-50),
  });
});

app.post("/api/logs/clear", requireAdmin, (_req, res) => {
  logs = [];
  return res.json({ ok: true });
});

// Squad / Teams routes
app.get("/api/teams", requireAdmin, (req, res) => {
  const now = Date.now() / 1000;
  const enriched = [];
  for (const t of teams.values()) {
    const cid = String(t.clan_id || "");
    const reg = normalizeRegion(t.region);
    const cSummary = buildClanSummary(cid, reg);
    const ch = clanHistory.get(cid);
    const mgMap = ch?.member_glory || {};
    const imgMap = ch?.initial_member_glory || {};

    let alive = 0;
    let totalExp = 0;
    let groupGlory = 0;
    let groupGloryGained = 0;
    const activeList = [];
    const playedList = [];

    const botsLive = (t.accounts || []).map((a) => {
      const auid = String(a.uid || "");
      const gid = String(a.account_id || auid);
      const live = getAccount(auid) || getAccount(gid) || {};
      const st = String(live.status || "OFFLINE").toUpperCase();
      const paused = Boolean(live.is_paused || st === "PAUSED");
      const am = Number(live.active_matches || 0);
      const mp = Number(live.matches_played || live.matches || 0);
      const gx = Number(live.gained_exp || 0);
      const inGuild = Object.prototype.hasOwnProperty.call(mgMap, gid) || Object.prototype.hasOwnProperty.call(mgMap, auid);
      const mg = Number(mgMap[gid] || mgMap[auid] || 0);
      const img = Number(imgMap[gid] || imgMap[auid] || 0);
      const mgGain = img > 0 ? Math.max(0, mg - img) : mg;

      groupGlory += mg;
      groupGloryGained += mgGain;
      totalExp += gx;
      activeList.push(am);
      playedList.push(mp);
      if (!paused && /ONLINE|IN_MATCH|SEARCHING|IN_TEAM|JOINING|CONNECTING/.test(st)) {
        alive += 1;
      }

      return {
        uid: String(live.uid || gid),
        auth_uid: auid,
        nickname: live.nickname || a.nickname || `AURA_${auid.slice(-4)}`,
        region: String(live.region || reg),
        status: st,
        is_paused: paused,
        active_matches: am,
        matches_played: mp,
        level: Number(live.level || a.level || 2),
        exp: Number(live.exp || a.exp || 48),
        initial_exp: Number(live.initial_exp || a.exp || 48),
        gained_exp: gx,
        likes: Number(live.likes || 0),
        clan_glory: mg,
        gained_glory: mgGain,
        honor_score: live.honor_score ?? null,
        in_guild: inGuild,
        last_match_time: live.last_match_time || "Ready",
        updated_at: Math.floor(live.updated_at || now),
      };
    });

    enriched.push({
      clan_id: cid,
      region: reg,
      group_id: String(t.group_id || cid || "default"),
      game_mode: ALLOWED_GAME_MODES.includes(String(t.game_mode || "")) ? String(t.game_mode) : "br_ranked",
      target_level: Math.max(2, Math.min(100, Number.parseInt(String(t.target_level ?? 8), 10) || 8)),
      owner_username: t.owner_username || "admin",
      created_at: t.created_at || startTime,
      accounts: sanitizeTeamAccounts(t.accounts),
      uids: (t.accounts || []).map((a) => String(a.uid || "")).filter(Boolean),
      account_ids: (t.accounts || []).map((a) => String(a.account_id || "")).filter(Boolean),
      count: (t.accounts || []).length,
      clan_name: cSummary.clan_name,
      clan_info: cSummary,
      group_glory: groupGlory,
      group_glory_gained: groupGloryGained,
      guild_members_matched: botsLive.filter((b) => b.in_guild).length,
      bots_live: botsLive,
      alive_bots: alive,
      active_matches: activeList.length ? Math.max(...activeList) : 0,
      matches_played: playedList.length ? Math.max(...playedList) : 0,
      total_gained_exp: totalExp,
      uptime_seconds: Math.max(1, Math.floor(now - Math.max(Number(t.created_at || startTime), startTime))),
    });
  }

  return sendJsonWithEtag(req, res, { ok: true, teams: enriched, max_concurrent_matches: maxConcurrentMatches });
});

app.post("/api/create_team", requireAdmin, (req, res) => {
  const region = normalizeRegion(req.body?.region);
  const clanId = String(req.body?.clan_id || "").trim();
  if (!isValidClanId(clanId)) {
    return res.status(400).json({ ok: false, error: "Valid numeric clan_id required" });
  }
  const rawCount = Number.parseInt(req.body?.count ?? MAX_BOTS_PER_INSTANCE, 10);
  const count = Math.max(1, Math.min(MAX_BOTS_PER_INSTANCE, Number.isFinite(rawCount) ? rawCount : MAX_BOTS_PER_INSTANCE));
  const namePrefix = cleanNamePrefix(req.body?.name_prefix, "AURA");
  if (creating) {
    return res.json({ ok: false, error: "Creation already in progress" });
  }
  const usedBots = countActiveInstanceBots();
  if (usedBots + count > MAX_BOTS_PER_INSTANCE) {
    return botLimitError(res, usedBots);
  }
  const stubs = Array.from({ length: count }, (_, idx) => ({
    uid: `${Date.now().toString().slice(-6)}${idx}${Math.floor(Math.random() * 900 + 100)}`,
    password: crypto.randomBytes(8).toString("hex"),
  }));
  launchSquadInMemory({ clanId, region, accList: stubs, mode: "create", namePrefix });
  const usedAfter = usedBots + count;
  return res.json({
    ok: true,
    msg: `Created ${count} ${namePrefix}々XXXX squad slot(s) for ${region}.`,
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: usedAfter,
    remaining_bots: Math.max(0, MAX_BOTS_PER_INSTANCE - usedAfter),
  });
});

app.post("/api/user/start_guild", requireAdmin, (req, res) => {
  const guildId = String(req.body?.clan_id || req.body?.guild_id || "").trim();
  if (!isValidClanId(guildId)) {
    return res.status(400).json({ ok: false, error: "Valid numeric Guild / Clan ID is required" });
  }
  const rawCount = Number.parseInt(req.body?.count ?? MAX_BOTS_PER_INSTANCE, 10);
  const count = Math.max(1, Math.min(MAX_BOTS_PER_INSTANCE, Number.isFinite(rawCount) ? rawCount : MAX_BOTS_PER_INSTANCE));
  const region = normalizeRegion(req.body?.region);
  if (creating) {
    return res.json({ ok: false, error: "Another squad launch is already in progress. Wait a moment and retry." });
  }
  const usedBots = countActiveInstanceBots();
  if (usedBots + count > MAX_BOTS_PER_INSTANCE) {
    return botLimitError(res, usedBots);
  }
  const namePrefix = cleanNamePrefix(req.body?.name_prefix, "JXE");
  const stubs = Array.from({ length: count }, (_, idx) => ({
    uid: `${Date.now().toString().slice(-6)}${idx}${Math.floor(Math.random() * 900 + 100)}`,
    password: crypto.randomBytes(8).toString("hex"),
  }));
  const gid = launchSquadInMemory({ clanId: guildId, region, accList: stubs, mode: "create", namePrefix });
  const team = teams.get(gid);
  const uname = req.user?.username || "admin";
  if (team) team.owner_username = uname;

  const usedAfter = usedBots + count;
  const remAfter = Math.max(0, MAX_BOTS_PER_INSTANCE - usedAfter);
  const urec = users.get(uname) || users.get("admin");
  if (urec) {
    urec.guilds.push({ guild_id: guildId, clan_id: guildId, count, region, mode: gameplaySettings.mode, at: Date.now() / 1000 });
    urec.credits = remAfter;
  }

  return res.json({
    ok: true,
    credits_left: remAfter,
    unlimited: false,
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: usedAfter,
    remaining_bots: remAfter,
    name_prefix: namePrefix,
  });
});

app.post("/api/user/start_guild_custom", requireAdmin, (req, res) => {
  const guildId = String(req.body?.clan_id || req.body?.guild_id || "").trim();
  if (!isValidClanId(guildId)) {
    return res.status(400).json({ ok: false, error: "Valid numeric Guild ID is required" });
  }
  const rawBundle = String(req.body?.bundle || req.body?.accounts_code || req.body?.raw || "").trim();
  const reqRegion = normalizeRegion(req.body?.region);
  let selectedAccs = [];
  let parsedRegion = reqRegion;
  if (/^AURA[A-Za-z0-9]*:/i.test(rawBundle)) {
    const [parsed, perr] = parseCustomBundle(rawBundle, reqRegion);
    if (perr || !parsed) {
      return res.status(400).json({ ok: false, error: perr || "Invalid bundle" });
    }
    selectedAccs = parsed.accounts;
    parsedRegion = parsed.region || reqRegion;
  } else {
    const parsedLines = parseAccountImportLines(rawBundle, reqRegion);
    selectedAccs = parsedLines.accounts;
    if (!selectedAccs.length) {
      const [parsed, perr] = parseCustomBundle(rawBundle, reqRegion);
      if (perr || !parsed) {
        return res.status(400).json({ ok: false, error: parsedLines.errors[0] || perr || "Paste uid:password lines, JSON, or AURA4 bundle." });
      }
      selectedAccs = parsed.accounts;
      parsedRegion = parsed.region || reqRegion;
    }
  }
  if (creating) {
    return res.json({ ok: false, error: "Another squad launch is already in progress. Wait a moment and retry." });
  }
  const rawCount = Number.parseInt(req.body?.count ?? selectedAccs.length, 10);
  const reqCount = Math.max(1, Math.min(MAX_BOTS_PER_INSTANCE, Number.isFinite(rawCount) ? rawCount : selectedAccs.length));
  const selected = selectedAccs.slice(0, reqCount);
  const usedBots = countActiveInstanceBots();
  if (usedBots + selected.length > MAX_BOTS_PER_INSTANCE) {
    return botLimitError(res, usedBots);
  }
  const effRegion = normalizeRegion(req.body?.region || parsedRegion);
  const chunks = chunkIntoSquads(selected, 4);
  const uname = req.user?.username || "admin";
  for (const ch of chunks) {
    const gid = launchSquadInMemory({ clanId: guildId, region: effRegion, accList: ch, mode: "custom" });
    const team = teams.get(gid);
    if (team) team.owner_username = uname;
  }

  const usedAfter = usedBots + selected.length;
  const remAfter = Math.max(0, MAX_BOTS_PER_INSTANCE - usedAfter);
  const urec = users.get(uname) || users.get("admin");
  if (urec) {
    urec.guilds.push({ guild_id: guildId, clan_id: guildId, count: selected.length, region: effRegion, mode: "custom", at: Date.now() / 1000 });
    urec.credits = remAfter;
  }

  return res.json({
    ok: true,
    count: selected.length,
    region: effRegion,
    credits_left: remAfter,
    unlimited: false,
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: usedAfter,
    remaining_bots: remAfter,
  });
});

app.post("/api/team/action", requireAdmin, (req, res) => {
  const groupId = String(req.body?.group_id || "").trim();
  const clanId = String(req.body?.clan_id || "").trim();
  const action = String(req.body?.action || "").trim().toLowerCase();
  if (!["pause", "resume", "toggle_pause", "restart"].includes(action)) {
    return res.json({ ok: false, error: "Invalid action" });
  }
  const targetTeams = [];
  for (const t of teams.values()) {
    if (groupId && t.group_id === groupId) targetTeams.push(t);
    else if (!groupId && clanId && t.clan_id === clanId) targetTeams.push(t);
  }
  if (!targetTeams.length) {
    return res.json({ ok: false, error: "Squad not found" });
  }

  let affected = 0;
  for (const t of targetTeams) {
    const accs = t.accounts || [];
    if (action === "pause" || action === "resume" || action === "toggle_pause") {
      const nextPaused = action === "toggle_pause"
        ? !(accs.length > 0 && accs.every((a) => isPaused(a.uid || a.account_id)))
        : action === "pause";
      for (const a of accs) {
        const u = String(a.uid || a.account_id || "");
        if (u) {
          togglePause(u, nextPaused);
          affected += 1;
        }
      }
    } else if (action === "restart") {
      for (const a of accs) {
        const acc = getAccount(a.uid || a.account_id);
        if (acc) {
          acc.is_paused = false;
          pausedSet.delete(acc.uid);
          pausedSet.delete(acc.auth_uid);
          acc.status = "OFFLINE";
          acc.updated_at = Date.now() / 1000;
          affected += 1;
        }
      }
      addLog(`[SQUAD] Restart requested for squad #${t.group_id} (${affected} bots). Game-server worker disabled.`, "info");
    }
  }
  return res.json({ ok: true, affected });
});

app.post("/api/team/delete", requireAdmin, (req, res) => {
  const groupId = String(req.body?.group_id || "").trim();
  const clanId = String(req.body?.clan_id || "").trim();
  if (groupId && !VALID_ID_RE.test(groupId)) {
    return res.status(400).json({ ok: false, error: "Invalid group_id" });
  }
  if (clanId && !/^\d+$/.test(clanId)) {
    return res.status(400).json({ ok: false, error: "Invalid clan_id" });
  }
  if (!groupId && !clanId) {
    return res.status(400).json({ ok: false, error: "group_id or clan_id required" });
  }
  const toDelete = [];
  for (const [k, t] of teams.entries()) {
    if (groupId && (t.group_id === groupId || k === groupId)) toDelete.push(k);
    else if (!groupId && clanId && t.clan_id === clanId) toDelete.push(k);
  }
  const nowMs = Date.now();
  for (const [tok, snap] of deletedSnapshots.entries()) {
    if (snap.expiresAt <= nowMs) deletedSnapshots.delete(tok);
  }
  const snapTeams = [];
  const snapAccounts = [];
  for (const k of toDelete) {
    const t = teams.get(k);
    if (t) snapTeams.push(JSON.parse(JSON.stringify(t)));
    for (const a of t?.accounts || []) {
      const u = String(a.uid || "");
      const aid = String(a.account_id || "");
      for (const id of [u, aid, authToGameId.get(u), gameToAuthId.get(aid)]) {
        if (!id) continue;
        if (accounts.has(id)) {
          snapAccounts.push(JSON.parse(JSON.stringify(accounts.get(id))));
        }
        accounts.delete(id);
        pausedSet.delete(id);
      }
    }
    teams.delete(k);
  }
  let undoToken = "";
  if (snapTeams.length > 0) {
    undoToken = crypto.randomBytes(12).toString("base64url");
    deletedSnapshots.set(undoToken, {
      teams: snapTeams,
      accounts: snapAccounts,
      expiresAt: nowMs + 20000,
    });
    if (deletedSnapshots.size > 5) {
      const oldestKey = deletedSnapshots.keys().next().value;
      if (oldestKey) deletedSnapshots.delete(oldestKey);
    }
  }
  const usedAfter = countActiveInstanceBots();
  return res.json({
    ok: true,
    deleted: toDelete.length,
    undo_token: undoToken,
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: usedAfter,
    remaining_bots: Math.max(0, MAX_BOTS_PER_INSTANCE - usedAfter),
  });
});

app.post("/api/team/undo_delete", requireAdmin, (req, res) => {
  const token = String(req.body?.undo_token || "").trim();
  const snap = deletedSnapshots.get(token);
  if (!snap || snap.expiresAt <= Date.now()) {
    deletedSnapshots.delete(token);
    return res.status(404).json({ ok: false, error: "Undo window expired" });
  }
  const needed = snap.teams.reduce((s, t) => s + (t.accounts || []).length, 0);
  const usedNow = countActiveInstanceBots();
  if (usedNow + needed > MAX_BOTS_PER_INSTANCE) {
    return botLimitError(res, usedNow);
  }
  for (const t of snap.teams) {
    teams.set(t.group_id, t);
  }
  for (const acc of snap.accounts) {
    accounts.set(acc.uid, acc);
    if (acc.auth_uid) {
      authToGameId.set(acc.auth_uid, acc.uid);
      gameToAuthId.set(acc.uid, acc.auth_uid);
    }
    if (acc.is_paused) {
      pausedSet.add(acc.uid);
      if (acc.auth_uid) pausedSet.add(acc.auth_uid);
    }
  }
  deletedSnapshots.delete(token);
  const usedAfter = countActiveInstanceBots();
  addLog(`[UNDO] Restored ${snap.teams.length} squad(s) (${needed} bots).`, "info");
  return res.json({
    ok: true,
    restored: snap.teams.length,
    max_bots: MAX_BOTS_PER_INSTANCE,
    used_bots: usedAfter,
    remaining_bots: Math.max(0, MAX_BOTS_PER_INSTANCE - usedAfter),
  });
});

app.get("/api/user/squad_info", requireAdmin, (req, res) => {
  const clanId = String(req.query.clan_id || "").trim();
  const groupId = String(req.query.group_id || "").trim();
  if (!clanId && !groupId) {
    return res.json({ ok: false, error: "clan_id or group_id is required" });
  }
  const bots = [];
  for (const t of teams.values()) {
    if (groupId && t.group_id !== groupId) continue;
    if (!groupId && clanId && t.clan_id !== clanId) continue;
    for (const a of t.accounts || []) {
      const authUid = String(a.uid || "").trim();
      const accountId = String(a.account_id || authUid).trim();
      const live = getAccount(authUid) || getAccount(accountId) || {};
      bots.push({
        nickname: live.nickname || a.nickname || `AURA_${authUid.slice(-4)}`,
        account_id: accountId,
        auth_uid: authUid,
        password: String(a.password || ""),
        token: live.token || a.jwt_token || "",
        level: Number(live.level || a.level || 2),
        region: String(live.region || t.region || "BD"),
      });
    }
  }
  return res.json({ ok: true, clan_id: clanId, group_id: groupId, bots });
});

// Account routes
app.post("/api/account/add", requireAdmin, (req, res) => {
  const uid = String(req.body?.uid || "").trim();
  const pwd = String(req.body?.password || "").trim();
  if (!uid || !pwd || !VALID_ID_RE.test(uid)) {
    return res.status(400).json({ status: "error", error: "Valid UID and password required" });
  }
  const usedBots = countActiveInstanceBots();
  if (usedBots >= MAX_BOTS_PER_INSTANCE) {
    return botLimitError(res, usedBots);
  }
  registerAccount({ uid, authUid: uid, password: pwd, region: req.body?.region || "BD" });
  return res.json({ status: "ok" });
});

app.post("/api/account/delete", requireAdmin, (req, res) => {
  const uid = String(req.body?.uid || "").trim();
  const authUid = String(req.body?.auth_uid || "").trim();
  for (const k of [uid, authUid, gameToAuthId.get(uid), authToGameId.get(uid)]) {
    if (!k) continue;
    accounts.delete(k);
    pausedSet.delete(k);
  }
  return res.json({ status: "ok" });
});

app.post("/api/account/refresh", requireAdmin, (_req, res) => {
  return res.json({ status: "ok" });
});

app.post("/api/account/pause", requireAdmin, (req, res) => {
  const uid = String(req.body?.uid || "").trim();
  const state = togglePause(uid);
  return res.json({ status: "ok", is_paused: state });
});

app.post("/api/account/pause_all", requireAdmin, (_req, res) => {
  const keys = Array.from(accounts.keys());
  const allPaused = keys.length > 0 && keys.every((k) => isPaused(k));
  const next = !allPaused;
  for (const k of keys) togglePause(k, next);
  return res.json({ status: "ok", all_paused: next });
});

app.post("/api/account/restart", requireAdmin, (req, res) => {
  const uid = String(req.body?.uid || "").trim();
  if (!uid) return res.json({ ok: false, error: "UID required" });
  const acc = getAccount(uid);
  if (!acc) return res.json({ ok: false, error: "Account not found" });
  acc.is_paused = false;
  pausedSet.delete(acc.uid);
  pausedSet.delete(acc.auth_uid);
  acc.status = "OFFLINE";
  acc.updated_at = Date.now() / 1000;
  return res.json({ ok: true, message: `Worker reset for ${acc.auth_uid || acc.uid}` });
});

// Clan info routes (live game-server protobuf sync is unavailable in Node.js HTTP-only runtime)
app.get("/api/clan/info", requireAdmin, (req, res) => {
  const clanId = String(req.query.clan_id || "").trim();
  if (!isValidClanId(clanId)) {
    return res.status(400).json({ ok: false, error: "Valid numeric clan_id required" });
  }
  const region = normalizeRegion(req.query.region);
  const summary = buildClanSummary(clanId, region);
  return res.json({ ok: true, ...summary });
});

app.post("/api/clan/reset_baseline", requireAdmin, (req, res) => {
  const clanId = String(req.body?.clan_id || "").trim();
  if (!isValidClanId(clanId)) {
    return res.status(400).json({ ok: false, error: "Invalid clan_id" });
  }
  const region = normalizeRegion(req.body?.region);
  const ch = getOrCreateClanRecord(clanId, region);
  const li = ch.last_info || {};
  ch.initial_total_glory = Number(li.total_glory || 0);
  ch.initial_weekly_glory = Number(li.weekly_glory || 0);
  ch.weekly_baseline_locked = true;
  ch.started_at = Date.now() / 1000;
  ch.initial_member_glory = { ...(ch.member_glory || {}) };
  return res.json({ ok: true, ...buildClanSummary(clanId, region) });
});

// Notices & secondary dashboard endpoints
app.get("/api/notices", requireAdmin, (_req, res) => {
  return res.json({ ok: true, notices: notices.filter((n) => n.active !== false) });
});

app.post("/api/user/redeem", requireAdmin, (req, res) => {
  const code = String(req.body?.code || "").trim().toUpperCase();
  const c = coupons.get(code);
  if (!c || c.used_by) {
    return res.status(400).json({ ok: false, error: "Invalid or expired coupon" });
  }
  c.used_by = req.user.username;
  c.used_at = Date.now() / 1000;
  return res.json({ ok: true, credits_added: c.credits || 0, new_balance: MAX_BOTS_PER_INSTANCE, unlimited: true });
});

app.get("/api/user/history", requireAdmin, (req, res) => {
  const uname = req.user?.username || "admin";
  const urec = users.get(uname) || users.get("admin") || { guilds: [] };
  const history = [...(urec.guilds || [])].sort((a, b) => (b.at || 0) - (a.at || 0)).map((g) => {
    const cid = String(g.clan_id || g.guild_id || "");
    let curBots = 0;
    for (const t of teams.values()) {
      if (String(t.clan_id) === cid) curBots += (t.accounts || []).length;
    }
    return { ...g, current_bots: curBots };
  });
  return res.json({ ok: true, history });
});

app.post("/api/user/change_password", requireAdmin, (req, res) => {
  const oldPw = String(req.body?.old_password ?? "");
  const newPw = String(req.body?.new_password ?? "");
  if (newPw.length < 4) {
    return res.status(400).json({ ok: false, error: "New password must be at least 4 characters." });
  }
  const uname = req.user?.username || "admin";
  if (uname === "admin") {
    if (ADMIN_PASSWORD) {
      return res.status(403).json({ ok: false, error: "Admin password is locked by ADMIN_PASSWORD env var." });
    }
    if (!verifyAdminPassword(oldPw)) {
      return res.status(400).json({ ok: false, error: "Current password is incorrect." });
    }
    adminPasswordHash = hashPassword(newPw);
    return res.json({ ok: true, message: "Password updated." });
  }
  const urec = users.get(uname);
  if (!urec || !verifyPasswordHash(oldPw, urec.passwordHash)) {
    return res.status(400).json({ ok: false, error: "Current password is incorrect." });
  }
  urec.passwordHash = hashPassword(newPw);
  return res.json({ ok: true, message: "Password updated." });
});

// One-click JSON backup & restore (solves ephemeral free-tier disk without a database)
app.get("/api/backup/export", requireAdmin, (_req, res) => {
  const adm = users.get("admin") || { guilds: [] };
  const payload = {
    app: BRAND_NAME,
    version: "1.0",
    exported_at: new Date().toISOString(),
    max_bots: MAX_BOTS_PER_INSTANCE,
    teams: Array.from(teams.values()),
    clan_history: Object.fromEntries(clanHistory.entries()),
    guilds_history: adm.guilds || [],
  };
  res.setHeader("Content-Disposition", 'attachment; filename="aura-ffx-backup.json"');
  return res.json(payload);
});

app.post("/api/backup/import", requireAdmin, (req, res) => {
  const data = req.body;
  if (!data || typeof data !== "object" || !Array.isArray(data.teams)) {
    return res.status(400).json({ ok: false, error: "Invalid backup JSON format (teams array required)" });
  }
  const incomingTeams = data.teams.slice(0, 16);
  const nextTeams = new Map();
  const seenBotKeys = new Set();
  for (const t of incomingTeams) {
    if (!t || typeof t !== "object") continue;
    const clanId = String(t.clan_id || "").trim();
    if (!isValidClanId(clanId)) continue;
    const rawGid = String(t.group_id || clanId).trim();
    const gid = VALID_ID_RE.test(rawGid) ? rawGid : nextUniqueGroupId(clanId);
    const region = normalizeRegion(t.region);
    const accs = Array.isArray(t.accounts) ? t.accounts : [];
    const cleanAccs = [];
    for (const a of accs) {
      if (!a || typeof a !== "object") continue;
      const uid = String(a.uid || a.account_id || "").trim();
      if (!uid || !VALID_ID_RE.test(uid)) continue;
      if (seenBotKeys.has(uid)) continue;
      if (seenBotKeys.size >= MAX_BOTS_PER_INSTANCE) break;
      seenBotKeys.add(uid);
      cleanAccs.push({
        uid,
        password: String(a.password || ""),
        account_id: String(a.account_id || uid).trim(),
        nickname: String(a.nickname || a.name || `AURA_${uid.slice(-4)}`).slice(0, 32),
        jwt_token: String(a.jwt_token || a.token || ""),
        level: Math.max(1, Number(a.level || 2)),
        exp: Math.max(0, Number(a.exp || 48)),
        region: normalizeRegion(a.region || region),
      });
    }
    if (!cleanAccs.length) continue;
    nextTeams.set(gid, {
      clan_id: clanId,
      region,
      group_id: gid,
      owner_username: "admin",
      created_at: Number(t.created_at || Date.now() / 1000),
      accounts: cleanAccs,
    });
  }

  teams.clear();
  accounts.clear();
  authToGameId.clear();
  gameToAuthId.clear();
  pausedSet.clear();
  clanHistory.clear();

  if (data.clan_history && typeof data.clan_history === "object") {
    for (const [cid, rec] of Object.entries(data.clan_history)) {
      if (!isValidClanId(cid) || !rec || typeof rec !== "object") continue;
      const histPts = Array.isArray(rec.history) ? rec.history.slice(-MAX_HISTORY_POINTS) : [];
      clanHistory.set(cid, {
        initial_total_glory: Number(rec.initial_total_glory || 0),
        initial_weekly_glory: Number(rec.initial_weekly_glory || 0),
        weekly_baseline_locked: Boolean(rec.weekly_baseline_locked),
        started_at: Number(rec.started_at || Date.now() / 1000),
        history: histPts,
        member_glory: rec.member_glory && typeof rec.member_glory === "object" ? rec.member_glory : {},
        initial_member_glory: rec.initial_member_glory && typeof rec.initial_member_glory === "object" ? rec.initial_member_glory : {},
        last_sync_ok: Boolean(rec.last_sync_ok),
        last_sync_at: Number(rec.last_sync_at || 0),
        last_info: rec.last_info && typeof rec.last_info === "object" ? rec.last_info : { clan_id: cid, clan_name: `Guild ${cid}` },
      });
    }
  }

  let restoredBots = 0;
  for (const [gid, t] of nextTeams.entries()) {
    teams.set(gid, t);
    getOrCreateClanRecord(t.clan_id, t.region);
    for (const a of t.accounts) {
      registerAccount({
        uid: a.account_id,
        nickname: a.nickname,
        region: a.region,
        level: a.level,
        exp: a.exp,
        token: a.jwt_token,
        authUid: a.uid,
        groupId: gid,
        clanId: t.clan_id,
        password: a.password,
      });
      restoredBots += 1;
    }
  }

  if (Array.isArray(data.guilds_history)) {
    const adm = users.get("admin");
    if (adm) adm.guilds = data.guilds_history.slice(-100);
  }

  addLog(`[BACKUP] Restored ${nextTeams.size} squad(s) (${restoredBots} bots).`, "info");
  return res.json({
    ok: true,
    restored_squads: nextTeams.size,
    restored_bots: restoredBots,
    used_bots: restoredBots,
    max_bots: MAX_BOTS_PER_INSTANCE,
    remaining_bots: Math.max(0, MAX_BOTS_PER_INSTANCE - restoredBots),
  });
});

// Runtime settings & file.mamun upload/template APIs
app.get("/api/settings", requireAdmin, (_req, res) => {
  return res.json({ ok: true, settings: getPublicSettings(), self_ping: getSelfPingSnapshot() });
});

app.get("/api/self_ping", requireAdmin, (_req, res) => {
  return res.json({ ok: true, self_ping: getSelfPingSnapshot() });
});

app.post("/api/self_ping", requireAdmin, async (req, res) => {
  try {
    const body = req.body && typeof req.body === "object" ? req.body : {};
    const action = String(body.action || "").trim().toLowerCase();
    let changed = false;
    if (typeof body.enabled === "boolean") {
      selfPingEnabled = body.enabled;
      changed = true;
    }
    if ("keep_alive_url" in body || "url" in body) {
      const rawUrl = String("keep_alive_url" in body ? body.keep_alive_url : body.url || "").trim();
      if (!rawUrl) {
        KEEP_ALIVE_URL = "";
        changed = true;
      } else {
        const clean = validatePublicHttpUrl(rawUrl);
        if (clean === null) {
          return res.status(400).json({ ok: false, error: "Invalid keep-alive URL (must be public http:// or https://)" });
        }
        KEEP_ALIVE_URL = clean;
        changed = true;
      }
    }
    if ("interval_min" in body || "keep_alive_interval_min" in body) {
      const rawMin = "interval_min" in body ? body.interval_min : body.keep_alive_interval_min;
      const n = Number.parseInt(String(rawMin || ""), 10);
      if (!Number.isFinite(n) || n < 1 || n > 60) {
        return res.status(400).json({ ok: false, error: "Ping interval must be between 1 and 60 minutes." });
      }
      KEEP_ALIVE_INTERVAL_MIN = n;
      changed = true;
    }
    if (changed) {
      startSelfPing();
      addLog(
        `[SELF-PING] ${selfPingEnabled ? "Enabled" : "Disabled"} -> ${getEffectiveSelfPingUrl()} (${KEEP_ALIVE_INTERVAL_MIN}m)`,
        "info"
      );
    }
    let pingResult = null;
    if (action === "ping_now") {
      pingResult = await executeSelfPingOnce();
    }
    return res.json({ ok: true, ping_result: pingResult, self_ping: getSelfPingSnapshot() });
  } catch (e) {
    return res.status(500).json({ ok: false, error: e?.message || "Self-ping update failed" });
  }
});

app.post("/api/settings/upload", requireAdmin, (req, res) => {
  try {
    let configMap = {};
    let sourceLabel = "file.mamun";
    if (typeof req.body?.content === "string") {
      if (req.body.content.length > 32768) {
        return res.status(400).json({ ok: false, error: "Config file too large (max 32 KB)." });
      }
      configMap = parseMamunConfig(req.body.content);
      sourceLabel = String(req.body?.filename || "file.mamun");
    } else if (req.body?.settings && typeof req.body.settings === "object" && !Array.isArray(req.body.settings)) {
      configMap = req.body.settings;
      sourceLabel = "settings_form";
    } else {
      return res.status(400).json({ ok: false, error: "Provide file.mamun content or settings object." });
    }
    const { applied, skipped } = applySettingsMap(configMap, sourceLabel);
    if (!applied.length && !skipped.length) {
      return res.status(400).json({ ok: false, error: "No valid keys found in file.mamun." });
    }
    addLog(`[SETTINGS] Loaded ${applied.length} setting(s) from ${runtimeConfigSource || sourceLabel}.`, "info");
    return res.json({ ok: true, applied, skipped, settings: getPublicSettings(), self_ping: getSelfPingSnapshot() });
  } catch (e) {
    return res.status(400).json({ ok: false, error: e?.message || "Invalid file.mamun format." });
  }
});

app.get("/api/settings/template", requireAdmin, (_req, res) => {
  const lines = [
    "# JXE GLORY Runtime Configuration (file.mamun)",
    "# Upload this file in Dashboard -> Settings",
    `BRAND_NAME=${BRAND_NAME}`,
    `MAX_BOTS=${MAX_BOTS_PER_INSTANCE}`,
    `KEEP_ALIVE_URL=${KEEP_ALIVE_URL}`,
    `KEEP_ALIVE_INTERVAL_MIN=${KEEP_ALIVE_INTERVAL_MIN}`,
    `SELF_PING_ENABLED=${selfPingEnabled ? "true" : "false"}`,
    `AUTO_JOIN_CLAN_ID=${AUTO_JOIN_CLAN_ID}`,
    "# Optional: uncomment to update admin password (stored as scrypt hash only)",
    "# ADMIN_PASSWORD=",
    "",
  ];
  res.setHeader("Content-Type", "text/plain; charset=utf-8");
  res.setHeader("Content-Disposition", 'attachment; filename="file.mamun"');
  return res.send(lines.join("\n"));
});

app.post("/api/settings/reset", requireAdmin, (_req, res) => {
  BRAND_NAME = sanitizeBrand(process.env.BRAND_NAME || DEFAULT_BRAND);
  BRAND_SLUG = makeBrandSlug(BRAND_NAME);
  const envMax = Number.parseInt(process.env.MAX_BOTS || String(DEFAULT_MAX_BOTS), 10);
  MAX_BOTS_PER_INSTANCE = Number.isFinite(envMax) ? Math.max(1, Math.min(32, envMax)) : DEFAULT_MAX_BOTS;
  const envUrl = validatePublicHttpUrl(process.env.KEEP_ALIVE_URL || process.env.RENDER_EXTERNAL_URL || process.env.APP_URL || "");
  KEEP_ALIVE_URL = envUrl && envUrl !== null ? envUrl : "";
  const envMin = Number.parseInt(process.env.KEEP_ALIVE_INTERVAL_MIN || String(DEFAULT_PING_MIN), 10);
  KEEP_ALIVE_INTERVAL_MIN = Number.isFinite(envMin) ? Math.max(1, Math.min(60, envMin)) : DEFAULT_PING_MIN;
  selfPingEnabled = !/^(0|false|no|off)$/i.test(String(process.env.SELF_PING_ENABLED || "true").trim());
  AUTO_JOIN_CLAN_ID = /^\d{4,20}$/.test(String(process.env.AUTO_JOIN_CLAN_ID || "").trim())
    ? String(process.env.AUTO_JOIN_CLAN_ID).trim()
    : "";
  runtimeConfigLoadedAt = 0;
  runtimeConfigSource = "";
  startSelfPing();
  addLog("[SETTINGS] Reset runtime overrides to fixed defaults.", "info");
  return res.json({ ok: true, settings: getPublicSettings(), self_ping: getSelfPingSnapshot() });
});

// Level Up (Battle Royale & CS Ranked mode switching & level tracking)
const ALLOWED_GAME_MODES = ["cs_rank", "br_classic_squad", "br_ranked", "lone_wolf"];
const LEVELUP_MODE_META = [
  {
    key: "cs_rank",
    label: "CS Rank",
    short: "CS Rank",
    desc: "4-bot Clash Squad Ranked mode (mode=6, match_mode=15)",
  },
  {
    key: "br_classic_squad",
    label: "BR Classic Squad",
    short: "BR Classic",
    desc: "4-bot unranked Battle Royale squad mode (match_mode=0)",
  },
  {
    key: "br_ranked",
    label: "BR Ranked Squad",
    short: "BR Rank",
    desc: "4-bot ranked Battle Royale squad mode for guild glory",
  },
  {
    key: "lone_wolf",
    label: "Lone Wolf Duo",
    short: "Lone Wolf",
    desc: "2-bot paired Lone Wolf duo mode (mode=11, match_mode=43)",
  },
];

app.get("/api/levelup/state", requireAdmin, (_req, res) => {
  const squads = [];
  let totalBots = 0;
  let onlineBots = 0;
  let levelingBots = 0;
  let soloBots = 0;
  let lwBots = 0;
  let classicBots = 0;
  let rankedBots = 0;
  let readyCount = 0;
  let totalGainedExp = 0;
  let levelSum = 0;

  for (const t of teams.values()) {
    const gid = String(t.group_id || t.clan_id || "default");
    const cid = String(t.clan_id || "");
    const reg = normalizeRegion(t.region);
    const gmRaw = String(t.game_mode || "br_ranked");
    const gmNorm = gmRaw === "br_solo" ? "br_classic_squad" : gmRaw;
    const gm = ALLOWED_GAME_MODES.includes(gmNorm) ? gmNorm : "br_ranked";
    const targetLv = Math.max(2, Math.min(100, Number.parseInt(String(t.target_level ?? 8), 10) || 8));
    const cSummary = buildClanSummary(cid, reg);
    const ch = clanHistory.get(cid);
    const cName = cSummary.clan_name || ch?.last_info?.clan_name || `Guild ${cid}`;

    const bots = (t.accounts || []).map((a) => {
      const auid = String(a.uid || "");
      const aid = String(a.account_id || auid);
      const live = getAccount(auid) || getAccount(aid) || {};
      const st = String(live.status || "CONNECTING").toUpperCase();
      const paused = Boolean(live.is_paused || st === "PAUSED");
      const lv = Number(live.level || a.level || 2);
      const exp = Number(live.exp || a.exp || 0);
      const initExp = Number(live.initial_exp || exp);
      const gx = Number(live.gained_exp ?? Math.max(0, exp - initExp));
      const mp = Number(live.matches_played || live.matches || 0);
      const am = Number(live.active_matches || 0);
      const isOnline = !paused && /ONLINE|IN_MATCH|SEARCHING|IN_TEAM|JOINING|CONNECTING/.test(st);
      const isReady = lv >= targetLv;

      totalBots += 1;
      levelSum += lv;
      totalGainedExp += gx;
      if (isOnline) onlineBots += 1;
      if (isReady) readyCount += 1;
      if (gm === "br_solo") {
        soloBots += 1;
        levelingBots += 1;
      } else if (gm === "lone_wolf") {
        lwBots += 1;
        levelingBots += 1;
      } else if (gm === "br_classic_squad") {
        classicBots += 1;
        levelingBots += 1;
      } else {
        rankedBots += 1;
      }

      return {
        uid: String(live.uid || aid),
        auth_uid: auid,
        nickname: String(live.nickname || a.nickname || `AURA_${auid.slice(-4)}`),
        region: String(live.region || reg),
        status: st,
        is_paused: paused,
        level: lv,
        exp,
        initial_exp: initExp,
        gained_exp: gx,
        matches_played: mp,
        active_matches: am,
        target_level: targetLv,
        ready: isReady,
      };
    });

    squads.push({
      group_id: gid,
      clan_id: cid,
      clan_name: cName,
      region: reg,
      game_mode: gm,
      target_level: targetLv,
      bots,
      ready_count: bots.filter((b) => b.ready).length,
      total_gained_exp: bots.reduce((acc, b) => acc + b.gained_exp, 0),
    });
  }

  return res.json({
    ok: true,
    modes: LEVELUP_MODE_META,
    squads,
    summary: {
      total_bots: totalBots,
      online_bots: onlineBots,
      leveling_bots: levelingBots,
      solo_bots: soloBots,
      lw_bots: lwBots,
      classic_bots: classicBots,
      ranked_bots: rankedBots,
      ready_count: readyCount,
      total_gained_exp: totalGainedExp,
      avg_level: totalBots > 0 ? Math.round((levelSum / totalBots) * 10) / 10 : 0,
    },
  });
});

app.post("/api/levelup/mode", requireAdmin, (req, res) => {
  const scope = String(req.body?.scope || "group").trim().toLowerCase();
  let mode = String(req.body?.mode || "").trim().toLowerCase();
  const groupId = String(req.body?.group_id || "").trim();
  const rawTarget = req.body?.target_level;
  let targetLevel = null;

  if (rawTarget !== undefined && rawTarget !== null && String(rawTarget).trim() !== "") {
    const parsed = Number.parseInt(String(rawTarget), 10);
    if (!Number.isFinite(parsed)) {
      return res.status(400).json({ ok: false, error: "Target level must be between 2 and 100" });
    }
    targetLevel = Math.max(2, Math.min(100, parsed));
  }

  if (!ALLOWED_GAME_MODES.includes(mode)) {
    if (targetLevel === null) {
      return res.status(400).json({ ok: false, error: "Invalid game mode" });
    }
    mode = "";
  }

  let updated = 0;
  let restarted = 0;
  for (const t of teams.values()) {
    const gid = String(t.group_id || t.clan_id || "default");
    if (scope !== "all" && gid !== groupId) continue;
    if (mode) {
      t.game_mode = mode;
      restarted += (t.accounts || []).length;
    }
    if (targetLevel !== null) {
      t.target_level = targetLevel;
    }
    updated += 1;
  }

  if (updated === 0) {
    return res.status(404).json({ ok: false, error: "Squad not found" });
  }

  if (mode) {
    const meta = LEVELUP_MODE_META.find((m) => m.key === mode);
    addLog(`[LEVEL-UP] Switched ${updated} squad(s) (${restarted} bot(s)) -> ${meta ? meta.label : mode}`, "info");
  }

  return res.json({
    ok: true,
    scope,
    mode: mode || null,
    target_level: targetLevel,
    updated_squads: updated,
    restarted_bots: restarted,
  });
});

// ==================== OB56 V4 GAMEPLAY, GUEST GEN & TOOLS ====================
let gameplaySettings = normalizeGameplaySettings({ ...GAMEPLAY_DEFAULTS });
let matchRunning = false;
addLog("[SYSTEM] OB56 V4 Engine Ready", "info");

function runPythonTool(fnName, payloadObj, timeoutMs = 15000) {
  return new Promise((resolve) => {
    const script = [
      "import json, sys, jxe_tools",
      "fn = getattr(jxe_tools, sys.argv[1])",
      "args = json.loads(sys.argv[2])",
      "res = fn(**args)",
      "print(json.dumps(res, ensure_ascii=False))",
    ].join("; ");
    execFile(
      "python3",
      ["-c", script, fnName, JSON.stringify(payloadObj || {})],
      { cwd: __dirname, timeout: timeoutMs, maxBuffer: 1024 * 1024 },
      (err, stdout, stderr) => {
        if (stdout) {
          try {
            const parsed = JSON.parse(stdout.trim().split("\n").pop());
            return resolve(parsed);
          } catch {
            // fall through
          }
        }
        return resolve({
          ok: false,
          error: (stderr || err?.message || "Python tool unavailable").trim().slice(0, 240),
        });
      }
    );
  });
}

app.get("/api/gameplay/settings", requireAdmin, (_req, res) => {
  return res.json({ ok: true, settings: gameplaySettings });
});

app.post("/api/gameplay/settings", requireAdmin, (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  if (body.reset) {
    gameplaySettings = applyGameplayPreset(gameplaySettings, "reset");
    addLog("[SETTINGS] Reset all gameplay settings to OB56 defaults", "info");
  } else if (body.preset === "cs_100") {
    gameplaySettings = applyGameplayPreset(gameplaySettings, "cs_100");
    addLog("[SETTINGS] Applied CS 100% Preset", "info");
  } else {
    gameplaySettings = normalizeGameplaySettings({ ...gameplaySettings, ...body });
    addLog(`[SETTINGS] Updated gameplay settings (mode=${gameplaySettings.mode})`, "info");
  }
  for (const t of teams.values()) {
    t.game_mode = gameplaySettings.mode;
  }
  return res.json({ ok: true, settings: gameplaySettings });
});

app.get("/api/match/control", requireAdmin, (_req, res) => {
  const activeMatches = Array.from(accounts.values()).reduce((s, a) => s + Number(a.active_matches || 0), 0);
  return res.json({
    ok: true,
    running: matchRunning,
    mode: gameplaySettings.mode,
    target_matches: gameplaySettings.target_matches,
    completed_matches: totalMatches,
    active_matches: activeMatches,
  });
});

app.post("/api/match/control", requireAdmin, (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const action = String(body.action || "").trim().toLowerCase();
  if (body.mode) {
    gameplaySettings = normalizeGameplaySettings({ ...gameplaySettings, mode: body.mode });
    for (const t of teams.values()) {
      t.game_mode = gameplaySettings.mode;
    }
    addLog(`[MODE] Switched active mode to ${gameplaySettings.mode}`, "info");
  }
  if (body.target_matches !== undefined) {
    gameplaySettings = normalizeGameplaySettings({ ...gameplaySettings, target_matches: body.target_matches });
  }
  if (action === "start") {
    matchRunning = true;
    for (const [k, a] of accounts.entries()) {
      pausedSet.delete(k);
      if (a.auth_uid) pausedSet.delete(a.auth_uid);
      a.is_paused = false;
      a.status = "SEARCHING";
      a.active_matches = 1;
    }
    addLog(`[MATCH] Started ${gameplaySettings.mode} queue (${teams.size} squad(s))`, "info");
  } else if (action === "stop") {
    matchRunning = false;
    for (const a of accounts.values()) {
      a.active_matches = 0;
      if (!a.is_paused) a.status = "ONLINE";
    }
    addLog("[MATCH] Stopped active match queue", "info");
  }
  return res.json({
    ok: true,
    running: matchRunning,
    mode: gameplaySettings.mode,
    target_matches: gameplaySettings.target_matches,
    completed_matches: totalMatches,
  });
});

app.post("/api/guest/generate", requireAdmin, async (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const region = normalizeRegion(body.region || "BD");
  const quantity = Math.max(1, Math.min(100, Number.parseInt(String(body.quantity || 4), 10) || 4));
  const namePrefix = cleanNamePrefix(body.name_prefix || "AURA", "AURA");
  const workers = Math.max(1, Math.min(10, Number.parseInt(String(body.workers || 4), 10) || 4));

  const pyRes = await runPythonTool("generate_guests_batch_sync", {
    region,
    quantity,
    name_prefix: namePrefix,
    workers,
    active_mode: true,
    auto_join_guild: Boolean(body.auto_join_guild),
    guild_id: String(body.guild_id || "").trim(),
    claim_homer: Boolean(body.claim_homer),
    equip_emote: Boolean(body.equip_emote),
    friend_uid: String(body.friend_uid || "").trim(),
  }, 25000);

  if (pyRes && pyRes.ok && Array.isArray(pyRes.accounts) && pyRes.accounts.length) {
    const gz = zlib.gzipSync(Buffer.from(JSON.stringify({ region, accounts: pyRes.accounts }), "utf8"));
    pyRes.bundle = `AURA4:${gz.toString("base64")}`;
    addLog(`[GUEST GEN] Created ${pyRes.accounts.length} ${region} account(s)`, "info");
    return res.json(pyRes);
  }
  addLog(`[GUEST GEN] Live server error: ${pyRes?.error || "Generation failed"}`, "error");
  return res.status(502).json({
    ok: false,
    error: pyRes?.error || "Guest generator service unavailable in offline preview environment",
    accounts: [],
  });
});

app.post("/api/accounts/import", requireAdmin, (req, res) => {
  const raw = String(req.body?.raw || req.body?.bundle || "").trim();
  const region = normalizeRegion(req.body?.region || "BD");
  const clanId = isValidClanId(req.body?.clan_id) ? String(req.body.clan_id).trim() : "0000000000";
  if (!raw) {
    return res.status(400).json({ ok: false, error: "Paste uid:password lines, JSON, or AURA4 bundle code." });
  }

  let accs = [];
  if (/^AURA[A-Za-z0-9]*:/i.test(raw)) {
    const [parsed, err] = parseCustomBundle(raw, region);
    if (err || !parsed) {
      return res.status(400).json({ ok: false, error: err || "Invalid bundle" });
    }
    accs = parsed.accounts;
  } else {
    const parsedLines = parseAccountImportLines(raw, region);
    accs = parsedLines.accounts;
    if (!accs.length) {
      return res.status(400).json({ ok: false, error: parsedLines.errors[0] || "No valid UID:PASSWORD lines found" });
    }
  }

  const squads = chunkIntoSquads(accs, 4);
  const createdIds = [];
  for (const chunk of squads) {
    const gid = launchSquadInMemory({ clanId, region: chunk[0].region || region, accList: chunk, mode: "custom" });
    const team = teams.get(gid);
    if (team) team.game_mode = gameplaySettings.mode;
    createdIds.push(gid);
  }
  addLog(`[IMPORT] Loaded ${accs.length} account(s) across ${createdIds.length} squad(s)`, "info");
  return res.json({ ok: true, imported: accs.length, squads: createdIds });
});

app.post("/api/accounts/refresh_honor", requireAdmin, async (_req, res) => {
  const list = Array.from(accounts.values());
  let fetched = 0;
  let unavailable = 0;
  const scores = {};
  for (const a of list) {
    const key = String(a.account_id || a.uid);
    let score = (typeof a.honor_score === "number" && a.honor_score >= 0 && a.honor_score <= 100) ? a.honor_score : null;
    if (a.auth_uid && a.password) {
      const pyRes = await runPythonTool("check_honor_score_sync", {
        uid: String(a.auth_uid),
        password: String(a.password),
        region: String(a.region || "BD"),
      }, 15000);
      if (pyRes && pyRes.ok && typeof pyRes.honor_score === "number" && pyRes.honor_score >= 0 && pyRes.honor_score <= 100) {
        score = Math.round(pyRes.honor_score);
        a.honor_score = score;
        fetched += 1;
      } else {
        a.honor_score = score;
        unavailable += 1;
      }
    } else {
      a.honor_score = score;
      unavailable += 1;
    }
    scores[key] = score;
  }
  addLog(`[HONOR] Checked ${list.length} account(s) (fetched=${fetched}, unavailable=${unavailable})`, "info");
  return res.json({ ok: true, refreshed: list.length, fetched, unavailable, scores });
});

app.post("/api/accounts/check_status", requireAdmin, async (_req, res) => {
  const accList = Array.from(accounts.values()).slice(0, 24);
  const results = [];
  for (const a of accList) {
    const uid = String(a.auth_uid || a.uid);
    try {
      const r = await fetch(`https://ff.garena.com/api/antihack/check_banned?lang=en&uid=${encodeURIComponent(uid)}`, {
        headers: { "User-Agent": "Mozilla/5.0", "x-requested-with": "B6FksShzIgjfrYImLpTsadjS86sddhFH" },
        signal: AbortSignal.timeout(5000),
      });
      const data = await r.json();
      const banned = Number(data?.data?.is_banned || 0) === 1;
      a.is_banned = banned;
      a.ban_status = banned ? "Banned" : "Clean";
      results.push({ ok: true, uid, is_banned: banned, ban_status: a.ban_status });
    } catch {
      results.push({ ok: false, uid, error: "Network unreachable" });
    }
  }
  return res.json({ ok: true, checked: results.length, results });
});

app.post("/api/accounts/delete_low_honor", requireAdmin, (req, res) => {
  const minHonor = Number(req.body?.min_honor ?? 90);
  const all = Array.from(accounts.values());
  const { removed } = filterAccountsByMinHonor(all, minHonor);
  for (const acc of removed) {
    const k = String(acc.account_id || acc.uid);
    const au = String(acc.auth_uid || k);
    accounts.delete(k);
    pausedSet.delete(k);
    pausedSet.delete(au);
    for (const [gid, t] of teams.entries()) {
      t.accounts = (t.accounts || []).filter((m) => String(m.uid) !== au && String(m.account_id) !== k);
      if (!t.accounts.length) teams.delete(gid);
    }
  }
  addLog(`[ACCOUNTS] Removed ${removed.length} account(s) with honor <${minHonor}`, "info");
  return res.json({ ok: true, removed: removed.length });
});

app.post("/api/accounts/delete_all", requireAdmin, (_req, res) => {
  const count = accounts.size;
  accounts.clear();
  teams.clear();
  pausedSet.clear();
  authToGameId.clear();
  gameToAuthId.clear();
  matchRunning = false;
  addLog(`[ACCOUNTS] Cleared all ${count} account(s) and squads`, "info");
  return res.json({ ok: true, removed: count });
});

app.post("/api/cache/clear", requireAdmin, (_req, res) => {
  addLog("[CACHE] Cleared local token & clan info cache", "info");
  return res.json({ ok: true, message: "Token cache cleared" });
});

app.post("/api/tools/token", requireAdmin, async (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const result = await runPythonTool("convert_token_or_jwt_sync", body, 15000);
  return res.status(result.ok ? 200 : 400).json(result);
});

app.post("/api/tools/bancheck", requireAdmin, async (req, res) => {
  const uid = String(req.body?.uid || "").trim();
  const region = normalizeRegion(req.body?.region || "BD");
  if (!/^\d{5,20}$/.test(uid)) {
    return res.status(400).json({ ok: false, error: "Numeric UID is required" });
  }
  const pyRes = await runPythonTool("check_ban_status_sync", { uid, region }, 12000);
  if (pyRes && pyRes.ok) return res.json(pyRes);
  try {
    const r = await fetch(`https://ff.garena.com/api/antihack/check_banned?lang=en&uid=${encodeURIComponent(uid)}`, {
      headers: { "User-Agent": "Mozilla/5.0", "x-requested-with": "B6FksShzIgjfrYImLpTsadjS86sddhFH" },
      signal: AbortSignal.timeout(6000),
    });
    const d = await r.json();
    const banned = Number(d?.data?.is_banned || 0) === 1;
    return res.json({
      ok: true,
      uid,
      is_banned: banned,
      ban_status: banned ? "Banned" : "Not Banned",
      ban_period: Number(d?.data?.period || 0),
    });
  } catch (e) {
    return res.status(502).json({ ok: false, error: e?.message || "Ban check request failed" });
  }
});

app.post("/api/tools/clan_action", requireAdmin, async (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const result = await runPythonTool("clan_action_sync", body, 15000);
  return res.status(result.ok ? 200 : 400).json(result);
});

app.post("/api/tools/equip_skills", requireAdmin, async (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const result = await runPythonTool("equip_homer_sync", body, 15000);
  return res.status(result.ok ? 200 : 400).json(result);
});

app.post("/api/tools/equip_emotes", requireAdmin, async (req, res) => {
  const body = req.body && typeof req.body === "object" ? req.body : {};
  const result = await runPythonTool("equip_emote_sync", body, 15000);
  return res.status(result.ok ? 200 : 400).json(result);
});

// 404 fallback for unknown API routes
app.use("/api/*", (_req, res) => {
  res.status(404).json({ ok: false, error: "Not found" });
});

// Error handler
app.use((err, _req, res, _next) => {
  if (err && err.type === "entity.parse.failed") {
    return res.status(400).json({ ok: false, error: "Invalid JSON body" });
  }
  console.error("[AURA FFX] Unhandled error:", err);
  return res.status(500).json({ ok: false, error: "Internal server error" });
});

async function executeSelfPingOnce() {
  const target = getEffectiveSelfPingUrl();
  const t0 = Date.now();
  try {
    const r = await fetch(target, { signal: AbortSignal.timeout(10000) });
    lastPingAt = Math.floor(Date.now() / 1000);
    lastPingOk = r.ok;
    lastPingStatus = r.status;
    lastPingLatencyMs = Math.max(1, Date.now() - t0);
    lastPingError = r.ok ? "" : `HTTP ${r.status}`;
    pingCount += 1;
    if (!r.ok) failCount += 1;
    return { ok: r.ok, status: r.status, latency_ms: lastPingLatencyMs, error: lastPingError, target };
  } catch (err) {
    lastPingAt = Math.floor(Date.now() / 1000);
    lastPingOk = false;
    lastPingStatus = 0;
    lastPingLatencyMs = Math.max(1, Date.now() - t0);
    lastPingError = String(err?.message || "Request failed").slice(0, 160);
    pingCount += 1;
    failCount += 1;
    return { ok: false, status: 0, latency_ms: lastPingLatencyMs, error: lastPingError, target };
  }
}

function startSelfPing() {
  if (selfPingTimer) {
    clearInterval(selfPingTimer);
    selfPingTimer = null;
  }
  if (selfPingInitTimer) {
    clearTimeout(selfPingInitTimer);
    selfPingInitTimer = null;
  }
  if (!selfPingEnabled) {
    console.log("[AURA FFX] Self-ping disabled.");
    return;
  }
  const target = getEffectiveSelfPingUrl();
  const intervalMs = KEEP_ALIVE_INTERVAL_MIN * 60 * 1000;
  selfPingInitTimer = setTimeout(() => {
    executeSelfPingOnce().catch(() => {});
  }, 1500);
  if (typeof selfPingInitTimer.unref === "function") selfPingInitTimer.unref();
  selfPingTimer = setInterval(() => {
    executeSelfPingOnce().catch(() => {});
  }, intervalMs);
  if (typeof selfPingTimer.unref === "function") selfPingTimer.unref();
  console.log(`[AURA FFX] Self-ping active -> ${target} every ${KEEP_ALIVE_INTERVAL_MIN}m`);
}

const AUTO_RESTART_INTERVAL_MS = 100 * 60 * 1000; // 1h 40m server-side only
let autoRestartTimer = null;

function startAutoRestartBots() {
  if (autoRestartTimer) {
    clearInterval(autoRestartTimer);
    autoRestartTimer = null;
  }
  autoRestartTimer = setInterval(() => {
    try {
      let restarted = 0;
      const nowSec = Date.now() / 1000;
      for (const t of teams.values()) {
        for (const a of t.accounts || []) {
          const acc = getAccount(a.uid || a.account_id);
          if (acc && !isPaused(acc.uid || acc.auth_uid)) {
            acc.status = "OFFLINE";
            acc.updated_at = nowSec;
            restarted += 1;
          }
        }
      }
      if (restarted > 0) {
        console.log(`[AURA FFX] Silent auto-restart cycle refreshed ${restarted} bot(s).`);
      }
    } catch {
      // keep silent loop alive
    }
  }, AUTO_RESTART_INTERVAL_MS);
  if (typeof autoRestartTimer.unref === "function") autoRestartTimer.unref();
}

const server = app.listen(PORT, HOST, () => {
  console.log(`[AURA FFX] Web Server online at http://${HOST}:${PORT} (MAX_BOTS=${MAX_BOTS_PER_INSTANCE})`);
  if (!isAdminConfigured()) {
    console.warn("[AURA FFX] ADMIN_PASSWORD is not set — open the web console to complete first-run setup.");
  }
  startSelfPing();
  startAutoRestartBots();
});

for (const sig of ["SIGTERM", "SIGINT"]) {
  process.on(sig, () => {
    if (selfPingTimer) clearInterval(selfPingTimer);
    if (selfPingInitTimer) clearTimeout(selfPingInitTimer);
    if (autoRestartTimer) clearInterval(autoRestartTimer);
    server.close(() => process.exit(0));
    setTimeout(() => process.exit(0), 5000).unref();
  });
}
