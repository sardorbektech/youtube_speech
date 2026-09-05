/**
 * YouTube Uzbek Speaker - Background Playback Keepalive (MAIN World)
 * Injected at document_start in the MAIN world to prevent YouTube from
 * detecting window blur, tab hidden state, and auto-pausing video playback
 * when switching to other desktop applications or tabs.
 */
(function () {
  'use strict';

  if (window.__yt_uzbek_main_keepalive__) return;
  window.__yt_uzbek_main_keepalive__ = true;

  try {
    // 1. Override document visibility properties so YouTube player scripts
    // always see the document as visible and focused.
    Object.defineProperty(Document.prototype, 'hidden', {
      get: () => false,
      configurable: true
    });

    Object.defineProperty(Document.prototype, 'visibilityState', {
      get: () => 'visible',
      configurable: true
    });

    Object.defineProperty(Document.prototype, 'webkitHidden', {
      get: () => false,
      configurable: true
    });

    Object.defineProperty(Document.prototype, 'webkitVisibilityState', {
      get: () => 'visible',
      configurable: true
    });

    Document.prototype.hasFocus = function () {
      return true;
    };

    // 2. Prevent visibilitychange & blur events from reaching YouTube player listeners
    const cancelVisibility = function (e) {
      if (e) {
        e.stopImmediatePropagation();
      }
    };

    window.addEventListener('visibilitychange', cancelVisibility, true);
    document.addEventListener('visibilitychange', cancelVisibility, true);
    window.addEventListener('webkitvisibilitychange', cancelVisibility, true);
    document.addEventListener('webkitvisibilitychange', cancelVisibility, true);

    window.addEventListener('blur', function (e) {
      if (e.target === window || e.target === document) {
        e.stopImmediatePropagation();
      }
    }, true);

    // 3. Prevent YouTube's native desktop inactivity auto-pause popup
    const dismissConfirm = () => {
      try {
        const confirmBtn = document.querySelector('yt-confirm-dialog-renderer button#confirm-button, yt-button-renderer#confirm-button button, .yt-spec-button-shape-next--call-to-action');
        if (confirmBtn && confirmBtn.offsetParent !== null) {
          confirmBtn.click();
        }
      } catch (err) {}
    };
    setInterval(dismissConfirm, 2000);

  } catch (err) {
    console.warn('[Dub Keepalive MAIN] Init error:', err);
  }
})();
