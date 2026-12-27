const test = require("node:test");
const assert = require("node:assert");
const { parseModel, describeStatus, describeVoice, describeSimilar, describeMusic, describeTranslation, QUALITIES, QUALITY_HINTS } =
  require("../extension/popup/popup_model.js");

test("tarjimon va model nomi tanlangan qiymatdan ajratiladi", () => {
  const cases = {
    google: ["google", "google"],
    "gemini:gemini-3.1-flash-lite": ["gemini", "gemini-3.1-flash-lite"],
    "openai:gpt-4o": ["openai", "gpt-4o"],
    "gpt-4o": ["openai", "gpt-4o"],
    "hf:OvozifyLabs/nllb-200-uz-en-v1": ["huggingface", "OvozifyLabs/nllb-200-uz-en-v1"],
    "anthropic/claude-haiku-5.5": ["openrouter", "anthropic/claude-haiku-5.5"],
    "": ["openrouter", "openrouter/free"]
  };
  for (const [value, [engine, model]] of Object.entries(cases)) {
    assert.deepStrictEqual(parseModel(value), { engine, model });
  }
});

test("holat matni öng muhim narsani aytadi", () => {
  const on = { dubEnabled: true, totalSegments: 4, activeSegmentIndex: 1 };
  assert.strictEqual(describeStatus({ dubEnabled: false }).percent, 0);
  assert.strictEqual(describeStatus({ ...on, isHolding: true, isVideoPaused: true }).percent, null);
  assert.deepStrictEqual(describeStatus({ ...on, isSpeaking: true }), { text: "Dublyaj ketmoqda", percent: 50 });
  assert.match(describeStatus({ ...on, nextSpeechTime: 65 }).text, /1:05/);
});

test("tovuş yöq bölsa sababi aytiladi", () => {
  for (const musicStatus of ["preparing", "youtube", "failed", "playing"]) {
    assert.ok(describeMusic({ dubEnabled: true, musicStatus }));
  }
  assert.strictEqual(describeMusic({ dubEnabled: false, musicStatus: "failed" }), "");
});

test("odamlar soni va tarjima soni körsatiladi", () => {
  assert.match(describeVoice("auto", "done", 2), /2/);
  assert.match(describeTranslation({ dubEnabled: true, totalSegments: 9, translationEngine: "gemini", aiCount: 9 }), /9/);
});

test("aktyorga öxşatiş nega hali eşitilmayotganini aytadi", () => {
  assert.match(describeSimilar("uz-UZ-SardorNeural", true), /Avto/);
  assert.match(describeSimilar("auto", true, { dubEnabled: true, similarReady: 0 }), /oddiy ovoz/);
  assert.match(describeSimilar("auto", true, { dubEnabled: true, similarReady: 2 }), /2/);
});

test("English voice shows its own state and has no actor matching", () => {
  assert.match(describeVoice("auto", "done", 3, "failed"), /ruxsatingiz kutilmoqda/);
  assert.match(describeVoice("auto", "done", 3, "done"), /3 xil ovoz/);
  assert.match(describeSimilar("auto", true, {}, "en"), /Ingliz tilida işlamaydi/);
});

test("every English voice level is explained", () => {
  assert.deepEqual(QUALITIES.map(([value]) => value), Object.keys(QUALITY_HINTS));
});
