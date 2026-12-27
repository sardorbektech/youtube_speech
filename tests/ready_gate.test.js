const test = require("node:test");
const assert = require("node:assert/strict");
const { createReadyGate, expectedSeconds, learnSeconds, speechRemaining, gateMessage } = require("../extension/content/ready_gate.js");

function setup(t) {
  t.mock.timers.enable({ apis: ["Date"], now: 1_000_000 });
  const video = { paused: false, plays: 0, pause() { this.paused = true; }, play() { this.paused = false; this.plays++; return Promise.resolve(); } };
  const env = { video, ad: false, state: { loaded: false, complete: false }, messages: [], ready: 0, learned: null };
  env.gate = createReadyGate({
    getVideo: () => video, isAdShowing: () => env.ad, getState: () => env.state,
    showMessage: text => env.messages.push(text), onReady: () => env.ready++, onPlayBlocked() {}, saveLearned: value => { env.learned = value; },
  });
  env.after = ms => { t.mock.timers.tick(ms); return env.gate.tick(); };
  return env;
}

test("video stays paused until the dub is ready, then continues by itself", t => {
  const env = setup(t);
  env.gate.begin("a", "gemini", "m");
  assert.equal(env.video.paused, true);
  env.video.paused = false; // foydalanuvçi Play bosdi
  env.gate.onPlay(true);
  assert.equal(env.video.paused, true);
  assert.equal(env.after(4000), true);
  assert.match(env.messages.at(-1), /taxminan 10 soniya qoldi.*Alt\+U/);
  env.state = { loaded: true, complete: true };
  assert.equal(env.after(4000), false);
  assert.equal(env.video.paused, false);
  assert.equal(env.ready, 1);
  assert.deepEqual(env.learned, { "gemini|m": 8 });
});

test("a video paused by the viewer is not started", t => {
  const env = setup(t);
  env.video.paused = true;
  env.gate.begin("a", "google", "");
  env.state = { loaded: true, complete: true };
  env.after(1000);
  assert.equal(env.video.plays, 0);
});

test("failure or switching the dub off releases the video at once", t => {
  const env = setup(t);
  env.gate.begin("a", "google", "");
  env.gate.release();
  assert.equal(env.video.paused, false);
  assert.equal(env.gate.isHolding(), false);
});

test("missing music or voice cannot hold the video forever", t => {
  const env = setup(t);
  env.gate.begin("a", "google", "");
  env.state = { loaded: true, complete: false };
  assert.equal(env.after(1000), true);
  assert.equal(env.after(31000), false);
});

test("ads are not paused", t => {
  const env = setup(t);
  env.ad = true;
  env.gate.begin("a", "google", "");
  assert.equal(env.video.paused, false);
  env.ad = false;
  env.after(300);
  assert.equal(env.video.paused, true);
});

test("speech recognition keeps its own estimate across repeated requests", t => {
  const env = setup(t);
  env.gate.begin("a", "google", "");
  env.gate.setSpeechProgress(0, 40);
  env.after(300);
  assert.match(env.messages.at(-1), /hisoblanmoqda/);
  t.mock.timers.tick(9700);
  env.gate.setSpeechProgress(20, 40);
  env.gate.begin("a", "google", "");
  env.gate.tick();
  assert.match(env.messages.at(-1), /taxminan 20 soniya/);
});

test("estimates learn from real runs and ignore cached ones", () => {
  assert.equal(expectedSeconds({ "gemini|m": 7 }, "gemini", "m"), 7);
  assert.equal(expectedSeconds({}, "unknown", ""), 10);
  assert.equal(learnSeconds(undefined, 9), 9);
  assert.equal(learnSeconds(10, 6), 8);
  assert.equal(learnSeconds(10, 1), 10);
  assert.equal(speechRemaining({ at: 0, ready: 5 }, { at: 5, ready: 5, needed: 9 }), null);
  assert.match(gateMessage(-1, false), /deyarli tayyor/);
  assert.match(gateMessage(75, false), /1 daqiqa 15 soniya/);
});

test("a voice that is still being made is waited for without a limit", t => {
  const env = setup(t);
  env.gate.begin("a", "google", "");
  env.state = { loaded: true, complete: false, patient: true, remaining: null };
  assert.equal(env.after(1000), true);
  assert.match(env.messages.at(-1), /vaqti hisoblanmoqda/);
  env.state = { ...env.state, remaining: 95 };
  assert.equal(env.after(120000), true);
  assert.match(env.messages.at(-1), /1 daqiqa 35 soniya qoldi/);
  env.state = { loaded: true, complete: true, patient: false };
  assert.equal(env.after(1000), false);
  // Bu kutiş tarjimon tezligi sifatida eslab qolinmaydi
  assert.equal(env.learned, null);
});
