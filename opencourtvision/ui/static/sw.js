/* OCV app-shell service worker.
 *
 * Caches only the static app shell (HTML entry, JS, CSS, brand assets) so
 * the installed PWA opens instantly and keeps its shell offline. Live data
 * is never cached: /api/ requests and video streams always go to the
 * network, so points, labels and jobs can never go stale behind the cache.
 */
"use strict";

var CACHE = "ocv-shell-v1";
var SHELL = [
  "/",
  "/manifest.webmanifest",
  "/static/app.js",
  "/static/pages.js",
  "/static/pwa.js",
  "/static/tokens.css",
  "/static/ocv-mark.svg",
  "/static/icon-192.png",
  "/static/icon-512.png"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE).then(function (cache) {
      return cache.addAll(SHELL);
    }).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (key) {
        if (key !== CACHE) {
          return caches.delete(key);
        }
      }));
    }).then(function () {
      return self.clients.claim();
    })
  );
});

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") {
    return;
  }
  var url = new URL(request.url);
  if (url.origin !== self.location.origin) {
    return;
  }
  if (url.pathname.indexOf("/api/") === 0) {
    return; // live data: network only, never cached
  }
  if (request.mode === "navigate") {
    // Page loads: freshest shell from the network, cached shell offline.
    event.respondWith(
      fetch(request).catch(function () {
        return caches.match("/");
      })
    );
    return;
  }
  if (url.pathname.indexOf("/static/") === 0 || url.pathname === "/manifest.webmanifest") {
    // Shell assets: cache-first, refreshed in the background.
    event.respondWith(
      caches.match(request).then(function (hit) {
        var network = fetch(request).then(function (response) {
          if (response && response.status === 200) {
            var copy = response.clone();
            caches.open(CACHE).then(function (cache) {
              cache.put(request, copy);
            });
          }
          return response;
        }).catch(function () {
          return hit;
        });
        return hit || network;
      })
    );
  }
});
