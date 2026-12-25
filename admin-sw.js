/* Shows admin notifications on the phone. It caches nothing, so the panel is always current. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

self.addEventListener('push', event => {
  let data = {};
  try {
    data = event.data.json();
  } catch (err) {
    // A notification must still be shown, or the browser may withdraw the permission.
  }
  event.waitUntil(self.registration.showNotification(data.title || 'Dhwani Admin', {
    body: data.body || 'Open the admin panel to see what is new.',
    icon: '/admin-icon-192.png',
    data: { tab: data.tab || 'enquiries' }
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const tab = (event.notification.data && event.notification.data.tab) || 'enquiries';
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const open = windows.find(w => new URL(w.url).pathname === '/admin.html');
    if (open) {
      open.postMessage({ openTab: tab });
      return open.focus();
    }
    return self.clients.openWindow(`/admin.html#${tab}`);
  })());
});
