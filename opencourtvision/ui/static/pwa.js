/* OCV PWA wiring: register the app-shell service worker and surface the
 * browser's install prompt on the header's Install button when offered.
 * Registration needs a secure context (localhost or https); on plain
 * same-network http the browser skips it and the page works as before.
 */
(function () {
  "use strict";

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(function () {
        /* not a secure context or offline: the UI still works uninstalled */
      });
    });
  }

  var deferredPrompt = null;

  function installButton() {
    return document.getElementById("installBtn");
  }

  window.addEventListener("beforeinstallprompt", function (event) {
    event.preventDefault();
    deferredPrompt = event;
    var btn = installButton();
    if (btn) {
      btn.hidden = false;
    }
  });

  window.addEventListener("appinstalled", function () {
    deferredPrompt = null;
    var btn = installButton();
    if (btn) {
      btn.hidden = true;
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    var btn = installButton();
    if (!btn) {
      return;
    }
    btn.addEventListener("click", function () {
      if (!deferredPrompt) {
        return;
      }
      deferredPrompt.prompt();
      deferredPrompt.userChoice.then(function () {
        deferredPrompt = null;
        btn.hidden = true;
      });
    });
  });
})();
