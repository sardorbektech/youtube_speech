const test = require("node:test");
const assert = require("node:assert/strict");
const { rateForRemaining, rateWithDrift, nextUnplayedIndex, plainModelName, isSelfSeek, startTimeFromUrl } = require("../extension/content/speech_sync.js");

test("audio that fits is played at natural speed", () => {
  assert.equal(rateForRemaining(2.0, 3.0), 1.0);
});

test("slightly long audio stays within 8 percent", () => {
  assert.equal(rateForRemaining(4.0, 3.0), 1.08);
  assert.ok(rateForRemaining(3.1, 3.0) < 1.05);
});

test("even hopelessly long audio never exceeds 1.25", () => {
  assert.equal(rateForRemaining(20, 2), 1.25);
  assert.equal(rateForRemaining(3, -5), 1.25);
});

test("drift correction never slows an urgent segment down", () => {
  assert.equal(rateWithDrift(1.2, 1), 1.2);
  assert.equal(rateWithDrift(1.0, 1), 1.08);
  assert.equal(rateWithDrift(1.0, 0.1), 1.0);
  assert.ok(rateWithDrift(1.0, -1) < 1);
});

test("a short segment is not skipped while the previous one runs late", () => {
  const segments = [
    { start: 0, max_window: 2 }, { start: 2, max_window: 0.8 }, { start: 2.8, max_window: 3 }
  ];
  assert.equal(nextUnplayedIndex(segments, 0, 3.0, () => false), 1);
  assert.equal(nextUnplayedIndex(segments, 0, 3.0, (s) => s.start === 2), 2);
  assert.equal(nextUnplayedIndex(segments, 0, 1.0, () => false), -1);
  assert.equal(nextUnplayedIndex(segments, 0, 5.0, () => false), 2);
});

test("saved and sent model names compare as equal", () => {
  assert.equal(plainModelName("gemini:gemini-3.1-flash-lite"), "gemini-3.1-flash-lite");
  assert.equal(plainModelName("anthropic/claude-haiku-5.5"), "anthropic/claude-haiku-5.5");
  assert.equal(plainModelName(undefined), "");
});

test("a tiny jump made by YouTube itself does not repeat the line", () => {
  assert.equal(isSelfSeek(14.2, 14.3), true);
  assert.equal(isSelfSeek(14.2, 9.2), false);
  assert.equal(isSelfSeek(null, 0), false);
});

test("a new video starts from the time in its link", () => {
  assert.equal(startTimeFromUrl("https://www.youtube.com/watch?v=a"), 0);
  assert.equal(startTimeFromUrl("https://www.youtube.com/watch?v=a&t=90"), 90);
  assert.equal(startTimeFromUrl("https://www.youtube.com/watch?v=a&t=1m30s"), 90);
});
