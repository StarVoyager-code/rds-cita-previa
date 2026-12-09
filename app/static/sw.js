/* Service worker with NO cache, on purpose.
 *
 * Its only job is to satisfy the install criteria of browsers that still
 * expect a fetch handler before offering "Install app". It stores nothing and
 * serves nothing from disk, so the application keeps a single source of truth:
 * the server. Offline support is explicitly future work (HANDOVER.md §5.1), and
 * this file must not start pretending otherwise.
 *
 * If someone later adds caching here, tests/test_installability.py will fail
 * and the privacy/consistency story has to be revisited: a cached page can
 * outlive the appointment it shows.
 */

self.addEventListener('install', () => {
    self.skipWaiting();
});

self.addEventListener('activate', (event) => {
    event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', () => {
    // Network only: no respondWith, no cache.
});
