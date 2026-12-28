import test from "node:test";
import assert from "node:assert/strict";
import {
  GAMEPLAY_DEFAULTS,
  normalizeGameplaySettings,
  applyGameplayPreset,
  formatMatchTarget,
  parseAccountImportLines,
  chunkIntoSquads,
  filterAccountsByMinHonor,
} from "../assets/dashboard-helpers.js";

test("normalizeGameplaySettings clamps bounds and applies defaults", () => {
  const s = normalizeGameplaySettings({
    mode: "invalid_mode",
    target_matches: -5,
    parallel_matches: 99,
    requeue_delay: 500,
    match_timeout: 10,
    cs_enemy_orbit: true,
  });
  assert.equal(s.mode, GAMEPLAY_DEFAULTS.mode);
  assert.equal(s.target_matches, 0);
  assert.equal(s.parallel_matches, 10);
  assert.equal(s.requeue_delay, 120);
  assert.equal(s.match_timeout, 120);
  assert.equal(s.cs_enemy_orbit, true);
  assert.equal(s.br_plane_unfollow, true);
});

test("applyGameplayPreset handles cs_100 and reset cleanly", () => {
  assert.equal(GAMEPLAY_DEFAULTS.br_zone_follow, true);
  const cs = applyGameplayPreset({ cs_zone_follow: false, br_zone_follow: false }, "cs_100");
  assert.equal(cs.mode, "cs_rank");
  assert.equal(cs.cs_zone_follow, true);
  assert.equal(cs.cs_homer_skill, true);
  assert.equal(cs.cs_obstacle_passthrough, true);
  assert.equal(cs.cs_enemy_orbit, false);
  assert.equal(cs.br_zone_follow, false);

  const reset = applyGameplayPreset(cs, "reset");
  assert.deepEqual(reset, GAMEPLAY_DEFAULTS);
  assert.equal(reset.br_zone_follow, true);
});

test("formatMatchTarget returns Unlimited for 0 and formatted label for numbers", () => {
  assert.deepEqual(formatMatchTarget(0), { label: "Unlimited", symbol: "∞", numeric: 0 });
  assert.deepEqual(formatMatchTarget(25), { label: "25 Matches", symbol: "25", numeric: 25 });
});

test("parseAccountImportLines parses colon/pipe lines and deduplicates UIDs", () => {
  const res = parseAccountImportLines(
    "123456789:PASS123\n123456789:DUPLICATE\n987654321|PASS456|IND\nbad_line",
    "BD"
  );
  assert.equal(res.accounts.length, 2);
  assert.equal(res.accounts[0].uid, "123456789");
  assert.equal(res.accounts[0].region, "BD");
  assert.equal(res.accounts[1].uid, "987654321");
  assert.equal(res.accounts[1].region, "IND");
  assert.equal(res.errors.length, 1);
});

test("chunkIntoSquads groups accounts into squads of 4", () => {
  const chunks = chunkIntoSquads([1, 2, 3, 4, 5, 6], 4);
  assert.equal(chunks.length, 2);
  assert.deepEqual(chunks[0], [1, 2, 3, 4]);
  assert.deepEqual(chunks[1], [5, 6]);
});

test("filterAccountsByMinHonor separates accounts below threshold while keeping unscored", () => {
  const { kept, removed } = filterAccountsByMinHonor(
    [
      { uid: "1", honor_score: 100 },
      { uid: "2", honor_score: 82 },
      { uid: "3", honor_score: null },
      { uid: "4", honor_score: 90 },
    ],
    90
  );
  assert.deepEqual(
    kept.map((a) => a.uid),
    ["1", "3", "4"]
  );
  assert.deepEqual(
    removed.map((a) => a.uid),
    ["2"]
  );
});
