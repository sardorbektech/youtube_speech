/** Inglizça ovoz işlamaganda pleyer ustida çiqadigan savol: javob berilguniça video pauzada turadi. */
const VOICE_DIALOG_TITLE = "Inglizça ovoz işlamayapti";
const VOICE_DIALOG_TEXT = "Edge ovoziga ötişga ruxsat berasizmi? U hissiyotsiz gapiradi, faqat şu videoda işlaydi.";
const VOICE_DIALOG_ACTIONS = [
  ["edge", "Edge ovozida davom etiş"],
  ["retry", "Qayta uriniş"],
  ["off", "Dublyajsiz köriş"]
];

/** @param deps getHost() — oyna joylaşadigan element, onChoice(action) → Promise<boolean> (bajarildimi) */
function createVoiceDialog(deps) {
  let box = null;

  function show(reason) {
    const host = deps.getHost();
    if (box?.isConnected && box.parentElement === host) {
      box.querySelector(".uz-dialog-reason").textContent = reason;
      return;
    }
    hide();
    box = build(reason);
    host.appendChild(box);
    box.querySelector("button").focus({ preventScroll: true });
  }

  function hide() {
    box?.remove();
    box = null;
  }

  function build(reason) {
    const dialog = document.createElement("div");
    dialog.className = "yt-uzbek-voice-dialog";
    dialog.setAttribute("role", "alertdialog");
    dialog.setAttribute("aria-label", VOICE_DIALOG_TITLE);
    dialog.append(
      element("p", "uz-dialog-title", VOICE_DIALOG_TITLE),
      element("p", "uz-dialog-reason", reason),
      element("p", "uz-dialog-text", VOICE_DIALOG_TEXT)
    );
    const buttons = element("div", "uz-dialog-actions", "");
    for (const [action, label] of VOICE_DIALOG_ACTIONS) {
      const button = element("button", `uz-dialog-${action}`, label);
      button.type = "button";
      button.addEventListener("click", () => choose(dialog, action));
      buttons.append(button);
    }
    dialog.append(buttons);
    // Aks holda YouTube bosişni pleyerniki deb hisoblab, videoni yurgizib yuboradi
    for (const type of ["click", "dblclick", "mousedown", "pointerdown", "keydown", "keyup"]) {
      dialog.addEventListener(type, event => event.stopPropagation());
    }
    return dialog;
  }

  async function choose(dialog, action) {
    const buttons = [...dialog.querySelectorAll("button")];
    buttons.forEach(button => { button.disabled = true; });
    if (await deps.onChoice(action)) {
      if (box === dialog) hide();
      return;
    }
    buttons.forEach(button => { button.disabled = false; });
    dialog.querySelector(".uz-dialog-reason").textContent = "Server javob bermadi, qayta bosing";
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  }

  return { show, hide, isOpen: () => !!box?.isConnected };
}

if (typeof module !== "undefined") {
  module.exports = { createVoiceDialog, VOICE_DIALOG_ACTIONS };
}
