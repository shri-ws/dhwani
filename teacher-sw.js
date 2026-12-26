/* Shows 1-day-before offline class plan notifications on the teacher's phone. Caches nothing so plans stay live. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

self.addEventListener('push', event => {
  let data = {};
  try {
    data = event.data.json();
  } catch (err) {
    // Always display a notification so browsers retain push permission.
  }
  const targetUrl = data.url || '/teacher.html#next';
  const targetDate = data.tab || 'next';
  event.waitUntil(self.registration.showNotification(data.title || 'Dhwani Teacher', {
    body: data.body || 'कल की offline classes का नया प्लान देखें।',
    icon: '/admin-icon-192.png',
    badge: '/admin-icon-192.png',
    tag: data.tag || `offline-plan-${targetDate}`,
    renotify: true,
    data: { url: targetUrl, date: targetDate }
  }));
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const payload = event.notification.data || {};
  const targetUrl = payload.url || '/teacher.html#next';
  const targetDate = payload.date || '';
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const open = windows.find(w => new URL(w.url).pathname === '/teacher.html');
    if (open) {
      open.postMessage({ openDate: targetDate });
      return open.focus();
    }
    return self.clients.openWindow(targetUrl);
  })());
});
