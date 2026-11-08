// On-page watchlist notifications only. No background push or cached pages.
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    const page = pages.find(client => new URL(client.url).origin === self.location.origin);
    if (page) { await page.focus(); page.postMessage({type:'open-auction'}); }
    else await self.clients.openWindow('/');
  })());
});
