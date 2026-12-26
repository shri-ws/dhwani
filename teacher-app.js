/* Phone app install & Web Push notification handler for Dhwani Teacher (teacher.html). */
(function () {
  const SW_URL = '/teacher-sw.js';
  const SW_SCOPE = '/teacher.html';

  const statusText = document.getElementById('teacher-push-text');
  const installBtn = document.getElementById('teacher-install-btn');
  const onBtn = document.getElementById('teacher-push-on-btn');
  const testBtn = document.getElementById('teacher-push-test-btn');
  const offBtn = document.getElementById('teacher-push-off-btn');
  const resultEl = document.getElementById('teacher-push-result');

  const isIOS = /iPhone|iPad|iPod/.test(navigator.userAgent) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const isInstalled = () => window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const isSupported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
  let installPrompt = null;

  function postJSON(path, body) {
    return window.teacherCallAPI(path, {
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
    if (worker && worker.state !== 'activated') {
      await new Promise((resolve, reject) => {
        worker.addEventListener('statechange', () => {
          if (worker.state === 'activated') resolve();
          if (worker.state === 'redundant') reject(new Error('App could not start. Please reload this page.'));
        });
      });
    }
    return reg;
  }

  async function subscribe() {
    const reg = await activeRegistration();
    const key = keyBytes((await window.teacherCallAPI('/api/offline/teacher/push/key')).key);
    let subscription = await reg.pushManager.getSubscription();
    if (subscription && !sameKey(subscription, key)) {
      await subscription.unsubscribe();
      subscription = null;
    }
    if (!subscription) {
      subscription = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    }
    await postJSON('/api/offline/teacher/push/subscribe', subscription.toJSON());
  }

  async function unsubscribe() {
    const subscription = isSupported && await currentSubscription();
    if (!subscription) return;
    try {
      await postJSON('/api/offline/teacher/push/unsubscribe', { endpoint: subscription.endpoint });
    } finally {
      await subscription.unsubscribe();
    }
  }

  async function render() {
    if (!statusText) return;
    const show = (el, visible) => el && el.classList.toggle('hidden', !visible);
    const subscribed = isSupported && Notification.permission === 'granted' && !!(await currentSubscription());
    show(installBtn, !!installPrompt && !isInstalled());
    show(onBtn, isSupported && !subscribed && Notification.permission !== 'denied');
    show(testBtn, subscribed);
    show(offBtn, subscribed);

    if (subscribed) {
      statusText.textContent = 'Push notifications ON हैं ✅ हर क्लास से 1 दिन पहले इस फोन पर अपडेट मिलेगा।';
    } else if (isIOS && !isInstalled()) {
      statusText.textContent = 'iPhone के लिए: Safari में Share बटन → "Add to Home Screen" चुनें, फिर Home Screen से ऐप खोलकर Notifications ON करें।';
    } else if (!isSupported) {
      statusText.textContent = 'इस ब्राउज़र में push notifications supported नहीं हैं। कृपया Android पर Chrome या iPhone पर Safari (iOS 16.4+) इस्तेमाल करें।';
    } else if (Notification.permission === 'denied') {
      statusText.textContent = 'Notifications ब्लॉक हैं। फोन/ब्राउज़र Settings में इस साइट के लिए Allow करें और फिर पेज reload करें।';
    } else {
      statusText.textContent = 'हर क्लास से 1 दिन पहले (रविवार, मंगलवार, शुक्रवार शाम) फोन पर नोटिफिकेशन पाने के लिए ON करें।';
    }
  }

  async function run(btn, action) {
    btn.disabled = true;
    if (resultEl) resultEl.textContent = '';
    try {
      const msg = await action();
      if (resultEl) resultEl.textContent = msg || '';
    } catch (err) {
      if (resultEl) resultEl.textContent = err.message || 'Something went wrong. Please try again.';
    } finally {
      btn.disabled = false;
      await render();
    }
  }

  window.addEventListener('beforeinstallprompt', e => {
    e.preventDefault();
    installPrompt = e;
    render();
  });
  window.addEventListener('appinstalled', () => { installPrompt = null; render(); });

  if (installBtn) {
    installBtn.addEventListener('click', () => run(installBtn, async () => {
      const prompt = installPrompt;
      installPrompt = null;
      await prompt.prompt();
      return '';
    }));
  }
  if (onBtn) {
    onBtn.addEventListener('click', () => run(onBtn, async () => {
      if (await Notification.requestPermission() !== 'granted') return 'Notification permission allow नहीं की गई।';
      await subscribe();
      return 'चालू हो गया! Check करने के लिए "Send Test" दबाएं।';
    }));
  }
  if (testBtn) {
    testBtn.addEventListener('click', () => run(testBtn, async () => {
      const data = await postJSON('/api/offline/teacher/push/test');
      return data.sent ? 'Test notification भेज दिया गया है! कुछ सेकंड में दिखेगा।' : 'Test delivery नहीं हुई। कृपया Notifications OFF करके फिर ON करें।';
    }));
  }
  if (offBtn) {
    offBtn.addEventListener('click', () => run(offBtn, async () => {
      await unsubscribe();
      return 'इस फोन पर notifications बंद कर दी गई हैं।';
    }));
  }

  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', e => {
      const dateStr = e.data && e.data.openDate;
      if (dateStr && /^\d{4}-\d{2}-\d{2}$/.test(dateStr) && typeof window.teacherLoadDate === 'function') {
        window.teacherLoadDate(dateStr);
      }
    });
  }

  window.teacherApp = {
    async start() {
      await render();
      if (!isSupported) return;
      try {
        await activeRegistration();
        if (Notification.permission === 'granted' && await currentSubscription()) {
          await subscribe();
        }
      } catch (err) {
        console.error('Teacher notifications refresh failed:', err);
      }
      await render();
    },
    stop: () => unsubscribe().catch(err => console.error('Teacher notifications stop failed:', err))
  };
})();
