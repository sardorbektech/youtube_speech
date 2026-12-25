const test = require("node:test");
const assert = require("node:assert/strict");
const { backgroundChunkAt, backgroundRate, isPlayerAudible, stepVolume } = require("../extension/content/background_sound.js");

test("video time maps to a chunk and a place inside it", () => {
  assert.deepEqual(backgroundChunkAt(0, 60), { index: 0, offset: 0 });
  assert.deepEqual(backgroundChunkAt(125, 60), { index: 2, offset: 5 });
});

test("small drift is corrected by a 2 percent speed change", () => {
  assert.equal(backgroundRate(1, 0.01), 1);
  assert.ok(backgroundRate(1, 0.1) < 1);
  assert.ok(backgroundRate(1.5, -0.1) > 1.5);
  assert.equal(backgroundRate(1, 0.04), 1);
  assert.ok(backgroundRate(1, 0.04, true) < 1);
});

test("program background plays only while the player itself is silent", () => {
  assert.equal(isPlayerAudible({ muted: false, volume: 0.5 }), true);
  assert.equal(isPlayerAudible({ muted: true, volume: 0.5 }), false);
  assert.equal(isPlayerAudible({ muted: false, volume: 0 }), false);
});

test("volume moves in small steps and lands on the target", () => {
  assert.equal(stepVolume(1, 0.95), 0.95);
  assert.ok(Math.abs(stepVolume(1, 0.3) - 0.88) < 1e-9);
});
