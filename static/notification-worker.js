// On-page watchlist notifications only. No background push or cached pages.
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const pages = await self.clients.matchAll({type: 'window', includeUncontrolled: true});
    const room = event.notification.data?.room || '';
    const target = room ? '/?room=' + encodeURIComponent(room) : '/?legacy=1';
    const page = pages.find(client => { const url=new URL(client.url); return url.origin===self.location.origin && (url.searchParams.get('room')||'')===room; });
    if (page) { await page.focus(); page.postMessage({type:'open-auction'}); }
    else await self.clients.openWindow(target);
  })());
});
