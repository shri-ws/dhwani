/* Phone app and notifications for the admin panel. Uses callAPI and switchAdminTab from admin.html. */
(function () {
  const SW_URL = '/admin-sw.js';
  const SW_SCOPE = '/admin.html';
  const text = document.getElementById('app-card-text');
  const installBtn = document.getElementById('app-install-btn');
  const onBtn = document.getElementById('push-on-btn');
  const testBtn = document.getElementById('push-test-btn');
  const offBtn = document.getElementById('push-off-btn');
  const result = document.getElementById('push-result');

  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isInstalled = () => window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const isSupported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  let installPrompt = null;

  function postJSON(path, body) {
    return callAPI(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }

  function keyBytes(key) {
    const base64 = (key + '='.repeat((4 - key.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/');
    return Uint8Array.from(atob(base64), c => c.charCodeAt(0));
  }

  function sameKey(subscription, key) {
    const current = subscription.options && subscription.options.applicationServerKey;
    if (!current) return true;
    const a = new Uint8Array(current);
    return a.length === key.length && a.every((byte, i) => byte === key[i]);
  }

  async function currentSubscription() {
    const reg = await navigator.serviceWorker.getRegistration(SW_SCOPE);
    return reg ? reg.pushManager.getSubscription() : null;
  }

  async function activeRegistration() {
    const reg = await navigator.serviceWorker.register(SW_URL, { scope: SW_SCOPE });
    const worker = reg.active || reg.waiting || reg.installing;
    if (worker.state !== 'activated') {
      await new Promise((resolve, reject) => {
        worker.addEventListener('statechange', () => {
          if (worker.state === 'activated') resolve();
          if (worker.state === 'redundant') reject(new Error('The app could not start. Please reload this page.'));
        });
      });
    }
    return reg;
  }

  // Also called when the panel opens, so a changed key or a lost server record repairs itself.
  async function subscribe() {
    const reg = await activeRegistration();
    const key = keyBytes((await callAPI('/api/admin/push/key')).key);
    let subscription = await reg.pushManager.getSubscription();
    if (subscription && !sameKey(subscription, key)) {
      await subscription.unsubscribe();
      subscription = null;
    }
    if (!subscription) {
      subscription = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    }
    await postJSON('/api/admin/push/subscribe', subscription.toJSON());
  }

  async function unsubscribe() {
    const subscription = isSupported && await currentSubscription();
    if (!subscription) return;
    try {
      await postJSON('/api/admin/push/unsubscribe', { endpoint: subscription.endpoint });
    } finally {
      await subscription.unsubscribe();
    }
  }

  async function render() {
    const show = (el, visible) => el.classList.toggle('hidden', !visible);
    const subscribed = isSupported && Notification.permission === 'granted' && !!(await currentSubscription());
    show(installBtn, !!installPrompt && !isInstalled());
    show(onBtn, isSupported && !subscribed && Notification.permission !== 'denied');
    show(testBtn, subscribed);
    show(offBtn, subscribed);
    if (subscribed) {
      text.textContent = 'Notifications are on for this device. New enquiries and paid bookings will appear here.';
    } else if (isIOS && !isInstalled()) {
      text.textContent = 'On iPhone: tap the Share button, choose "Add to Home Screen", then open Dhwani Admin from your home screen and turn on notifications there.';
    } else if (!isSupported) {
      text.textContent = 'This browser cannot show notifications. Please use Chrome on Android, or Safari on iPhone (iOS 16.4 or later).';
    } else if (Notification.permission === 'denied') {
      text.textContent = 'Notifications are blocked. Allow them for this site in your phone or browser settings, then open this page again.';
    } else {
      text.textContent = 'Get a notification on this device when someone asks for a demo, sends a message or pays for a booking.';
    }
  }

  async function run(button, action) {
    button.disabled = true;
    result.textContent = '';
    try {
      result.textContent = await action() || '';
    } catch (err) {
      result.textContent = err.message || 'Something went wrong. Please try again.';
    } finally {
      button.disabled = false;
      await render();
    }
  }

  window.addEventListener('beforeinstallprompt', e => {
    e.preventDefault();
    installPrompt = e;
    render();
  });
  window.addEventListener('appinstalled', () => { installPrompt = null; render(); });

  installBtn.addEventListener('click', () => run(installBtn, async () => {
    const prompt = installPrompt;
    installPrompt = null;
    await prompt.prompt();
  }));
  onBtn.addEventListener('click', () => run(onBtn, async () => {
    if (await Notification.requestPermission() !== 'granted') return 'Notifications were not allowed.';
    await subscribe();
    return 'Done. Send a test to check it.';
  }));
  testBtn.addEventListener('click', () => run(testBtn, async () => {
    const data = await postJSON('/api/admin/push/test');
    return data.sent ? 'Test sent. It should appear in a few seconds.'
      : 'The test could not be delivered. Turn notifications off and on again.';
  }));
  offBtn.addEventListener('click', () => run(offBtn, async () => {
    await unsubscribe();
    return 'Notifications are off for this device.';
  }));

  function openTab(tab) {
    if (tab && document.getElementById(`menu-${tab}`)) switchAdminTab(tab);
  }
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', e => openTab(e.data && e.data.openTab));
  }

  // admin.html calls these once the admin's login is confirmed, and before logging out.
  window.adminApp = {
    async start() {
      openTab(location.hash.slice(1) || 'dashboard');
      await render();
      if (!isSupported) return;
      try {
        await activeRegistration();
        if (Notification.permission === 'granted' && await currentSubscription()) await subscribe();
      } catch (err) {
        console.error('Notifications could not be refreshed:', err);
      }
      await render();
    },
    stop: () => unsubscribe().catch(err => console.error('Notifications could not be turned off:', err))
  };
})();
