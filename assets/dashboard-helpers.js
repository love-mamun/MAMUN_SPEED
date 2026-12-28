/**
 * Pure dashboard & protocol helper utilities shared between UI and tests.
 */

export const GAMEPLAY_DEFAULTS = Object.freeze({
  mode: "br_ranked",
  target_matches: 0,
  parallel_matches: 1,
  requeue_delay: 3.0,
  match_timeout: 1380,
  auto_accept_friend: true,
  early_requeue_on_death: true,
  cs_zone_follow: true,
  cs_homer_skill: true,
  cs_obstacle_passthrough: true,
  cs_enemy_orbit: false,
  cs_periodic_jump: false,
  br_plane_unfollow: true,
  br_obstacle_passthrough: true,
  br_zone_follow: true,
  br_homer_skill: true,
  br_enemy_orbit: true,
  br_periodic_jump: false,
});

export function normalizeGameplaySettings(input = {}) {
  const src = input && typeof input === "object" ? input : {};
  const allowedModes = new Set(["cs_rank", "br_ranked", "br_classic_squad", "lone_wolf"]);
  const mode = allowedModes.has(String(src.mode || "").trim())
    ? String(src.mode).trim()
    : GAMEPLAY_DEFAULTS.mode;

  const parsedTarget = Number.parseInt(String(src.target_matches ?? GAMEPLAY_DEFAULTS.target_matches), 10);
  const target_matches = Number.isFinite(parsedTarget) && parsedTarget > 0 ? Math.min(99999, parsedTarget) : 0;

  const parsedParallel = Number.parseInt(String(src.parallel_matches ?? GAMEPLAY_DEFAULTS.parallel_matches), 10);
  const parallel_matches = Number.isFinite(parsedParallel) ? Math.max(0, Math.min(10, parsedParallel)) : GAMEPLAY_DEFAULTS.parallel_matches;

  const parsedDelay = Number.parseFloat(String(src.requeue_delay ?? GAMEPLAY_DEFAULTS.requeue_delay));
  const requeue_delay = Number.isFinite(parsedDelay) ? Math.max(0, Math.min(120, Math.round(parsedDelay * 10) / 10)) : GAMEPLAY_DEFAULTS.requeue_delay;

  const parsedTimeout = Number.parseInt(String(src.match_timeout ?? GAMEPLAY_DEFAULTS.match_timeout), 10);
  const match_timeout = Number.isFinite(parsedTimeout) ? Math.max(120, Math.min(7200, parsedTimeout)) : GAMEPLAY_DEFAULTS.match_timeout;

  const boolVal = (k) => (src[k] === undefined ? GAMEPLAY_DEFAULTS[k] : Boolean(src[k]));

  return {
    mode,
    target_matches,
    parallel_matches,
    requeue_delay,
    match_timeout,
    auto_accept_friend: boolVal("auto_accept_friend"),
    early_requeue_on_death: boolVal("early_requeue_on_death"),
    cs_zone_follow: boolVal("cs_zone_follow"),
    cs_homer_skill: boolVal("cs_homer_skill"),
    cs_obstacle_passthrough: boolVal("cs_obstacle_passthrough"),
    cs_enemy_orbit: boolVal("cs_enemy_orbit"),
    cs_periodic_jump: boolVal("cs_periodic_jump"),
    br_plane_unfollow: boolVal("br_plane_unfollow"),
    br_obstacle_passthrough: boolVal("br_obstacle_passthrough"),
    br_zone_follow: boolVal("br_zone_follow"),
    br_homer_skill: boolVal("br_homer_skill"),
    br_enemy_orbit: boolVal("br_enemy_orbit"),
    br_periodic_jump: boolVal("br_periodic_jump"),
  };
}

export function applyGameplayPreset(current = {}, preset = "cs_100") {
  const base = normalizeGameplaySettings(current);
  if (preset === "reset") {
    return { ...GAMEPLAY_DEFAULTS };
  }
  if (preset === "cs_100") {
    return {
      ...base,
      mode: "cs_rank",
      requeue_delay: 1.5,
      auto_accept_friend: true,
      early_requeue_on_death: true,
      cs_zone_follow: true,
      cs_homer_skill: true,
      cs_obstacle_passthrough: true,
      cs_enemy_orbit: false,
      cs_periodic_jump: false,
    };
  }
  return base;
}

export function formatMatchTarget(targetMatches) {
  const num = Number.parseInt(String(targetMatches || 0), 10);
  if (!Number.isFinite(num) || num <= 0) {
    return { label: "Unlimited", symbol: "∞", numeric: 0 };
  }
  return { label: `${num} Matches`, symbol: String(num), numeric: num };
}

export function parseAccountImportLines(rawText, fallbackRegion = "BD") {
  const txt = String(rawText || "").trim();
  if (!txt) return { accounts: [], errors: ["Input is empty"] };
  const region = String(fallbackRegion || "BD").trim().toUpperCase() || "BD";
  const out = [];
  const seen = new Set();
  const errors = [];

  // JSON array or object with accounts
  if (txt.startsWith("[") || txt.startsWith("{")) {
    try {
      const parsed = JSON.parse(txt);
      const list = Array.isArray(parsed) ? parsed : (Array.isArray(parsed?.accounts) ? parsed.accounts : []);
      for (const item of list) {
        if (!item || typeof item !== "object") continue;
        const uid = String(item.uid || item.account_id || "").trim();
        const password = String(item.password || "").trim();
        if (!/^\d{5,20}$/.test(uid) || !password || seen.has(uid)) continue;
        seen.add(uid);
        out.push({
          uid,
          password,
          account_id: String(item.account_id || uid).trim(),
          name: String(item.name || item.nickname || `AURA_${uid.slice(-4)}`).trim(),
          region: String(item.region || region).toUpperCase(),
          jwt_token: String(item.jwt_token || item.token || "").trim(),
        });
      }
      if (!out.length) errors.push("No valid accounts found in JSON");
      return { accounts: out, errors };
    } catch {
      errors.push("Invalid JSON payload");
      return { accounts: [], errors };
    }
  }

  const lines = txt.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
  for (const line of lines) {
    if (line.startsWith("#")) continue;
    const match = line.match(/^(\d{5,20})\s*[:|,;\t ]\s*([^:|,;\t\s]+)(?:\s*[:|,;\t ]\s*([^:|,;\t\s]+))?/);
    if (!match) {
      errors.push(`Unrecognized line: ${line.slice(0, 40)}`);
      continue;
    }
    const uid = match[1];
    const password = match[2];
    const lineRegion = match[3] ? match[3].toUpperCase() : region;
    if (seen.has(uid)) continue;
    seen.add(uid);
    out.push({
      uid,
      password,
      account_id: uid,
      name: `AURA_${uid.slice(-4)}`,
      region: lineRegion,
      jwt_token: "",
    });
  }
  return { accounts: out, errors };
}

export function chunkIntoSquads(items, size = 4) {
  const list = Array.isArray(items) ? items : [];
  const step = Math.max(1, Number.parseInt(String(size || 4), 10) || 4);
  const chunks = [];
  for (let i = 0; i < list.length; i += step) {
    chunks.push(list.slice(i, i + step));
  }
  return chunks;
}

export function filterAccountsByMinHonor(accounts, minHonor = 90) {
  const threshold = Number(minHonor ?? 90);
  const list = Array.isArray(accounts) ? accounts : [];
  const kept = [];
  const removed = [];
  for (const acc of list) {
    const score = acc?.honor_score;
    if (typeof score === "number" && Number.isFinite(score) && score < threshold) {
      removed.push(acc);
    } else {
      kept.push(acc);
    }
  }
  return { kept, removed };
}

if (typeof window !== "undefined") {
  window.AuraHelpers = {
    GAMEPLAY_DEFAULTS,
    normalizeGameplaySettings,
    applyGameplayPreset,
    formatMatchTarget,
    parseAccountImportLines,
    chunkIntoSquads,
    filterAccountsByMinHonor,
  };
}
