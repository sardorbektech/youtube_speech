const test = require("node:test");
const assert = require("node:assert/strict");
const { createLocalVoice } = require("../extension/content/local_voice.js");
const { createVoiceDialog } = require("../extension/content/voice_dialog.js");

const settle = () => new Promise(resolve => setImmediate(resolve));

function setup(t) {
  t.mock.timers.enable({ apis: ["Date", "setInterval"], now: 1_000_000 });
  const env = { position: 5, reply: { status: "working", error: null, wait: 40, lines: [] }, calls: [], events: [], ok: true };
  env.voice = createLocalVoice({
    request: async (path, options) => {
      env.calls.push([path, options]);
      if (env.broken) throw new Error("offline");
      return { ok: env.ok, status: 200, json: async () => env.reply };
    },
    getPosition: () => env.position,
    getRate: () => 1.5,
    onLines: lines => env.events.push(["lines", lines.length]),
    onFailed: reason => env.events.push(["failed", reason]),
    onRecovered: () => env.events.push(["recovered"]),
    onLost: () => env.events.push(["lost"]),
    onTakenOver: () => env.events.push(["taken"])
  });
  env.next = async ms => { t.mock.timers.tick(ms); await settle(); };
  t.after(() => env.voice.stop());
  return env;
}

test("video starts only when the reserve is large enough", async t => {
  const env = setup(t);
  env.voice.start("a");
  assert.equal(env.voice.canStart(), false);
  await settle();
  assert.match(env.calls[0][0], /video_id=a&position=5&rate=1.5/);
  assert.equal(env.voice.getWait(), 40);
  assert.equal(env.voice.canStart(), false);
  env.reply = { ...env.reply, wait: 0 };
  await env.next(1000);
  assert.equal(env.voice.canStart(), true);
});

test("jumping elsewhere makes the old estimate invalid", async t => {
  const env = setup(t);
  env.reply.wait = 0;
  env.voice.start("a");
  await settle();
  env.voice.moved();
  assert.equal(env.voice.canStart(), false);
  await env.next(1000);
  assert.equal(env.voice.canStart(), true);
});

test("failure asks the viewer and never counts as ready", async t => {
  const env = setup(t);
  env.reply = { status: "failed", error: "sabab", wait: 0, lines: [] };
  env.voice.start("a");
  await settle();
  assert.deepEqual(env.events.at(-1), ["failed", "sabab"]);
  assert.equal(env.voice.canStart(), false);
  assert.equal(await env.voice.decide("retry"), true);
  assert.deepEqual(JSON.parse(env.calls.at(-1)[1].body), { video_id: "a", action: "retry" });
  env.reply = { status: "working", error: null, wait: 3, lines: [] };
  await env.next(1000);
  assert.deepEqual(env.events.at(-1), ["recovered"]);
});

test("a dead server releases the video instead of holding it forever", async t => {
  const env = setup(t);
  env.broken = true;
  env.voice.start("a");
  await settle();
  await env.next(5000);
  assert.equal(env.voice.isActive(), true);
  await env.next(6000);
  assert.deepEqual(env.events, [["lost"]]);
  assert.equal(env.voice.isActive(), false);
  assert.equal(await env.voice.decide("edge"), false);
});

test("another tab taking the voice is reported once", async t => {
  const env = setup(t);
  env.reply = { status: "off", error: null, wait: null, lines: [] };
  env.voice.start("a");
  await settle();
  await env.next(3000);
  assert.deepEqual(env.events, [["taken"]]);
});

class FakeNode {
  constructor(tag) { Object.assign(this, { tag, children: [], listeners: {}, attributes: {}, className: "", textContent: "", disabled: false, parentElement: null }); }
  get isConnected() { return this.tag === "body" || !!this.parentElement?.isConnected; }
  append(...nodes) { nodes.forEach(node => this.appendChild(node)); }
  appendChild(node) { node.parentElement = this; this.children.push(node); }
  remove() { this.parentElement.children = this.parentElement.children.filter(node => node !== this); this.parentElement = null; }
  setAttribute(name, value) { this.attributes[name] = value; }
  addEventListener(type, listener) { this.listeners[type] = listener; }
  focus() { this.focused = true; }
  querySelectorAll(selector) {
    const own = this.children.flatMap(node => [node, ...node.querySelectorAll(selector)]);
    return [...new Set(own)].filter(node => selector.startsWith(".") ? node.className === selector.slice(1) : node.tag === selector);
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0]; }
}

test("the window stays open until the choice has reached the server", async t => {
  global.document = { createElement: tag => new FakeNode(tag) };
  t.after(() => { delete global.document; });
  const host = new FakeNode("body");
  const choices = [];
  let works = false;
  const dialog = createVoiceDialog({ getHost: () => host, onChoice: async action => { choices.push(action); return works; } });
  dialog.show("birinçi sabab");
  dialog.show("ikkinçi sabab");
  assert.equal(host.children.length, 1);
  const reason = host.querySelector(".uz-dialog-reason");
  assert.equal(reason.textContent, "ikkinçi sabab");
  const buttons = host.querySelectorAll("button");
  assert.deepEqual(buttons.map(b => b.className), ["uz-dialog-edge", "uz-dialog-retry", "uz-dialog-off"]);
  await buttons[0].listeners.click();
  assert.equal(dialog.isOpen(), true);
  assert.equal(buttons[0].disabled, false);
  works = true;
  await buttons[1].listeners.click();
  assert.equal(dialog.isOpen(), false);
  assert.deepEqual(choices, ["edge", "retry"]);
});
