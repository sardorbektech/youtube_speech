/**
 * YouTube Uzbek Speaker - Background Service Worker (Manifest V3)
 * - Klaviatura yorliqlari (Alt+U) orqali tezkor boşqaruv.
 * - Xatoliklar va diagnostika jurnalini yuritiş (oxirgi 50 ta voqea).
 * - Kengaytma holati va sozlamalarini xavfsiz sinxronlaş.
 */

const MAX_LOG_ENTRIES = 50;

// Kengaytma örnatilganda yoki yangilanganda
chrome.runtime.onInstalled.addListener(async (details) => {
  const existing = await chrome.storage.local.get("securityToken");
  if (!existing.securityToken) {
    // Kengaytma va backend aloqasi uçun unikal xavfsizlik tokeni
    const token = Array.from(crypto.getRandomValues(new Uint8Array(16)))
      .map(b => b.toString(16).padStart(2, "0"))
      .join("");
    await chrome.storage.local.set({ securityToken: token });
  }

  // Eski standart ovoz (Sardor) avtomatik saqlangan edi: bir marta yangi avto rejimga ötkazamiz
  const { voice, voiceAutoMigrated } = await chrome.storage.local.get(["voice", "voiceAutoMigrated"]);
  if (!voiceAutoMigrated) {
    const oldDefaults = ["uz-UZ-SardorNeural", "ru-RU-DmitryNeural", "en-US-GuyNeural"];
    await chrome.storage.local.set({
      voiceAutoMigrated: true,
      ...(oldDefaults.includes(voice) ? { voice: "auto" } : {})
    });
  }

  addDiagnosticLog("system", `Kengaytma o'rnatildi/yangilandi: ${details.reason} (v${chrome.runtime.getManifest().version})`);
});

// Klaviatura yorliği (Alt+U) bosilganda
chrome.commands.onCommand.addListener(async (command) => {
  if (command === "toggle-dubbing") {
    try {
      const [activeTab] = await chrome.tabs.query({ active: true, currentWindow: true });
      if (activeTab && activeTab.url && activeTab.url.includes("youtube.com/watch")) {
        chrome.tabs.sendMessage(activeTab.id, { action: "TOGGLE_DUBBING" }, (response) => {
          if (chrome.runtime.lastError) {
            addDiagnosticLog("error", `Klaviatura buyrug'i yuborilmadi: ${chrome.runtime.lastError.message}`);
          } else if (response) {
            addDiagnosticLog("user", `Alt+U bosildi: Dublyaj ${response.enabled ? "yoqildi" : "o'chirildi"}`);
          }
        });
      }
    } catch (err) {
      addDiagnosticLog("error", `onCommand xatolik: ${err.message}`);
    }
  }
});

// Diagnostika jurnaliga yoziş
async function addDiagnosticLog(level, message) {
  try {
    const timestamp = new Date().toLocaleTimeString();
    const entry = { timestamp, level, message };
    const { diagnosticLogs = [] } = await chrome.storage.local.get("diagnosticLogs");
    diagnosticLogs.unshift(entry);
    if (diagnosticLogs.length > MAX_LOG_ENTRIES) {
      diagnosticLogs.length = MAX_LOG_ENTRIES;
    }
    await chrome.storage.local.set({ diagnosticLogs });
  } catch (e) {
    console.warn("addDiagnosticLog:", e);
  }
}

// Xabarlarni eşitiş
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "LOG_DIAGNOSTIC") {
    addDiagnosticLog(request.level || "info", request.message || "");
    sendResponse({ success: true });
  } else if (request.action === "CLEAR_DIAGNOSTICS") {
    chrome.storage.local.set({ diagnosticLogs: [] }, () => {
      sendResponse({ success: true });
    });
    return true;
  }
  return true;
});
