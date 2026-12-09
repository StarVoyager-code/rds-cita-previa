/* Separate file on purpose: the page is served with a CSP that forbids inline
 * scripts, and keeping this out of app.js avoids touching the interface code
 * (D4's area) for a change that has nothing to do with the interface.
 */

if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
        navigator.serviceWorker.register('/sw.js').catch(() => {
            /* Not fatal: without a worker the app still works in the browser,
             * it just may not offer the install prompt on older versions. */
        });
    });
}
