/* Free demo form, contact form and WhatsApp button, shared by all public pages. */
(function () {
  const WHATSAPP_NUMBER = '918874826336';
  const DEFAULT_TEXT = 'Namaste! I would like a free 20-minute Bharatanatyam demo class.';
  // The API can take up to a minute to wake up when nobody has used it for a while.
  const REQUEST_TIMEOUT_MS = 75000;
  const SLOW_NOTICE_MS = 5000;

  function whatsappUrl(text) {
    return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(text || DEFAULT_TEXT)}`;
  }

  function addFloatingButton() {
    const link = document.createElement('a');
    link.className = 'wa-float';
    link.href = whatsappUrl();
    link.target = '_blank';
    link.rel = 'noopener';
    link.setAttribute('aria-label', 'Chat with us on WhatsApp');
    link.innerHTML = '<i class="fa-brands fa-whatsapp" aria-hidden="true"></i><span>WhatsApp</span>';
    document.body.appendChild(link);
  }

  function showStatus(box, kind, text, waText, waLabel) {
    box.className = `form-status ${kind}`;
    box.textContent = text;
    if (waText) {
      const link = document.createElement('a');
      link.href = whatsappUrl(waText);
      link.target = '_blank';
      link.rel = 'noopener';
      link.className = 'form-status-wa';
      link.textContent = waLabel;
      box.appendChild(link);
    }
    box.hidden = false;
  }

  async function post(path, payload) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const res = await fetch(`${window.API_BASE_URL || ''}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
        signal: controller.signal
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'We could not send your details.');
      if (data.status !== 'success') throw new Error('We could not send your details.');
    } catch (err) {
      // fetch reports network failures as TypeError and timeouts as AbortError.
      if (err.name === 'TypeError' || err.name === 'AbortError') {
        throw new Error('We could not reach our server.');
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  }

  function wireForm(form, { path, collect, whatsappText, successText, successLabel }) {
    const box = form.querySelector('.form-status');
    const button = form.querySelector('button[type="submit"]');
    const label = button.textContent;

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      if (button.disabled) return;
      const payload = collect();
      const waText = whatsappText(payload);
      button.disabled = true;
      button.textContent = 'Sending...';
      box.hidden = true;
      const slow = setTimeout(
        () => showStatus(box, 'info', 'Still sending. This can take up to a minute, please keep this page open.'),
        SLOW_NOTICE_MS
      );
      try {
        await post(path, payload);
        form.reset();
        showStatus(box, 'success', successText, waText, successLabel);
      } catch (err) {
        showStatus(box, 'error', `${err.message} Your details are still here. You can try again, or `,
          waText, 'send them on WhatsApp');
      } finally {
        clearTimeout(slow);
        button.disabled = false;
        button.textContent = label;
      }
    });
  }

  function value(id) {
    return document.getElementById(id).value.trim();
  }

  document.addEventListener('DOMContentLoaded', () => {
    addFloatingButton();
    document.querySelectorAll('[data-whatsapp-link]').forEach(a => { a.href = whatsappUrl(); });

    const demoForm = document.getElementById('demo-form');
    if (demoForm) {
      wireForm(demoForm, {
        path: '/api/demo-request',
        collect: () => ({
          name: value('demo-name'),
          student_age: value('demo-age'),
          country: value('demo-country'),
          whatsapp: value('demo-whatsapp'),
          preferred_time: value('demo-time'),
          website: value('demo-website'),
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
          source: new URLSearchParams(window.location.search).get('from') || 'website'
        }),
        whatsappText: p => `Namaste! I would like a free 20-minute Bharatanatyam demo.\nName: ${p.name}\n` +
          `Student age: ${p.student_age}\nCountry: ${p.country}\nPreferred time: ${p.preferred_time || 'Flexible'}`,
        successText: 'Thank you! We have your request and will message you on WhatsApp to fix a time. ',
        successLabel: 'Message us now to fix it sooner'
      });
    }

    const queryForm = document.getElementById('query-form');
    if (queryForm) {
      wireForm(queryForm, {
        path: '/api/submit-query',
        collect: () => ({
          name: value('query-name'),
          email: value('query-email'),
          message: value('query-message')
        }),
        whatsappText: p => `Namaste! I am ${p.name}.\n${p.message}`,
        successText: 'Thank you! We have your message and will reply by email. ',
        successLabel: 'Or chat with us on WhatsApp'
      });
    }
  });
})();
