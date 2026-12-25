const test = require("node:test");
const assert = require("node:assert/strict");
const { backgroundChunkAt, backgroundRate } = require("../extension/content/background_sound.js");

test("video time maps to a chunk and a place inside it", () => {
  assert.deepEqual(backgroundChunkAt(0, 60), { index: 0, offset: 0 });
  assert.deepEqual(backgroundChunkAt(125, 60), { index: 2, offset: 5 });
});

test("small drift is corrected by a 4 percent speed change", () => {
  assert.equal(backgroundRate(1, 0.01), 1);
  assert.ok(backgroundRate(1, 0.1) < 1);
  assert.ok(backgroundRate(1.5, -0.1) > 1.5);
});
