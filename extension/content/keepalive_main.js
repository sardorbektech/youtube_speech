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

    // 3. Prevent YouTube's "Video paused. Continue watching?" inactivity popup.
    // YouTube decides inactivity from window._lact (last activity time), so keep it fresh.
    setInterval(() => {
      if (typeof window._lact === 'number') {
        window._lact = Date.now();
      }
    }, 60000);

    // Fallback: confirm the dialog only when it is the popup-container confirm dialog AND the
    // main video is paused. (The old generic `.yt-spec-button-shape-next--call-to-action`
    // selector also matched unrelated buttons on the page and clicked them every 2 seconds.)
    const dismissConfirm = () => {
      try {
        const video = document.querySelector('video.html5-main-video');
        if (!video || !video.paused) return;
        const confirmBtn = document.querySelector(
          'ytd-popup-container yt-confirm-dialog-renderer #confirm-button button, ' +
          'ytd-popup-container yt-confirm-dialog-renderer button#confirm-button'
        );
        if (confirmBtn && confirmBtn.offsetParent !== null) {
          confirmBtn.click();
        }
      } catch (err) {
        console.debug('[Dub Keepalive MAIN] dismissConfirm:', err);
      }
    };
    setInterval(dismissConfirm, 2000);

    // 4. Answer caption-track requests from the isolated content script.
    // Only the MAIN world can call movie_player.getPlayerResponse(), which (unlike the
    // initial <script> tags) stays correct after YouTube SPA navigation.
    window.addEventListener('message', (event) => {
      const data = event.data;
      if (event.source !== window || !data || data.type !== 'YS_GET_CAPTION_TRACKS') return;
      let tracks = [];
      try {
        const player = document.getElementById('movie_player');
        const resp = player && typeof player.getPlayerResponse === 'function' ? player.getPlayerResponse() : null;
        const sameVideo = !data.videoId || (resp && resp.videoDetails && resp.videoDetails.videoId === data.videoId);
        if (resp && sameVideo) {
          tracks = (resp.captions && resp.captions.playerCaptionsTracklistRenderer &&
            resp.captions.playerCaptionsTracklistRenderer.captionTracks) || [];
        }
      } catch (err) {
        console.debug('[Dub Keepalive MAIN] caption tracks:', err);
      }
      const plain = tracks.map((t) => ({ baseUrl: t.baseUrl, languageCode: t.languageCode, kind: t.kind || '' }));
      window.postMessage({ type: 'YS_CAPTION_TRACKS', requestId: data.requestId, tracks: plain }, window.location.origin);
    });

  } catch (err) {
    console.warn('[Dub Keepalive MAIN] Init error:', err);
  }
})();
