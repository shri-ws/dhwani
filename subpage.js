/* ==========================================================================
   Modular Subpage Script - Dhwani Dance School (Shared Header Controls)
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
    // 1. Theme Toggle Controller
    const themeToggleBtn = document.getElementById('theme-toggle-btn');
    const themeIcon = document.getElementById('theme-icon');
    
    if (themeToggleBtn) {
        themeToggleBtn.addEventListener('click', () => {
            document.body.classList.toggle('light-theme');
            const isLight = document.body.classList.contains('light-theme');
            localStorage.setItem('theme', isLight ? 'light' : 'dark');
            if (themeIcon) {
                themeIcon.className = isLight ? 'fa-solid fa-sun' : 'fa-solid fa-moon';
            }
        });

        // Initialize theme on load
        const savedTheme = localStorage.getItem('theme');
        if (savedTheme === 'light') {
            document.body.classList.add('light-theme');
            if (themeIcon) {
                themeIcon.className = 'fa-solid fa-sun';
            }
        }
    }

    // 2. Profile Click -> open Dashboard only after trial/course booking (or trainer/admin)
    const profileTriggerBtn = document.getElementById('profile-trigger-btn');
    if (profileTriggerBtn) {
        profileTriggerBtn.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            let s = null;
            try { s = JSON.parse(localStorage.getItem('userSession')); } catch (err) {}
            const role = (s && s.role) || 'learner';
            if (role === 'admin') window.location.href = 'admin.html';
            else if (role === 'trainer' || (s && s.has_paid)) window.location.href = 'dashboard.html';
            else window.location.href = 'register.html';
        });
    }

    // 3. User Authentication Sync (synced with server session + userSession)
    const headerLogoutBtn = document.getElementById('header-logout-btn');
    const headerLoginTrigger = document.getElementById('header-login-trigger');
    const loggedOutActions = document.getElementById('logged-out-actions');
    const userProfileMenu = document.getElementById('user-profile-menu');
    const headerUsername = document.getElementById('header-username');
    const apiBase = window.API_BASE_URL || '';

    function applyHeaderAuth(session) {
        const canAccessDashboard = !!(session && (session.role === 'admin' || session.role === 'trainer' || session.has_paid));
        document.querySelectorAll('[data-dashboard-nav]').forEach(el => {
            el.style.display = canAccessDashboard ? '' : 'none';
        });
        if (session && session.email) {
            if (loggedOutActions) loggedOutActions.style.display = 'none';
            if (userProfileMenu) userProfileMenu.style.display = 'block';
            if (headerUsername) {
                headerUsername.textContent = (session.name || 'Student').split(' ')[0];
            }
        } else {
            if (loggedOutActions) loggedOutActions.style.display = 'flex';
            if (userProfileMenu) userProfileMenu.style.display = 'none';
        }
    }

    let cachedSession = null;
    try { cachedSession = JSON.parse(localStorage.getItem('userSession')); } catch (e) {}
    applyHeaderAuth(cachedSession);

    fetch(`${apiBase}/api/user-session`, { credentials: 'include' })
        .then(r => r.ok ? r.json() : { logged_in: false })
        .then(data => {
            if (data.logged_in && data.user) {
                const synced = {
                    name: data.user.name,
                    email: data.user.email,
                    role: data.user.role || 'learner',
                    has_paid: !!data.user.has_paid
                };
                localStorage.setItem('userSession', JSON.stringify(synced));
                applyHeaderAuth(synced);
            } else {
                localStorage.removeItem('userSession');
                applyHeaderAuth(null);
            }
        })
        .catch(() => {});

    if (headerLogoutBtn) {
        headerLogoutBtn.addEventListener('click', (e) => {
            e.preventDefault();
            fetch(`${apiBase}/api/logout`, { method: 'POST', credentials: 'include' })
                .finally(() => {
                    localStorage.removeItem('userSession');
                    window.location.reload();
                });
        });
    }

    if (headerLoginTrigger) {
        headerLoginTrigger.addEventListener('click', () => {
            window.location.href = 'index.html?showLogin=true';
        });
    }

    // 4. Visitor IP-based pricing sync on subpages (e.g. classes.html, one-year-course.html, bharatanatyam-online-classes.html)
    const annualPriceEls = document.querySelectorAll('[data-annual-price]');
    const trialCtaEls = document.querySelectorAll('[data-trial-cta]');
    const trialPriceEls = document.querySelectorAll('[data-trial-cta-price]');
    const hourlyRateEls = document.querySelectorAll('[data-hourly-rate]');
    if (annualPriceEls.length || trialCtaEls.length || trialPriceEls.length || hourlyRateEls.length) {
        fetch(`${apiBase}/api/config`)
            .then(r => r.ok ? r.json() : null)
            .then(cfg => {
                if (!cfg || !cfg.pricing) return;
                const sym = cfg.pricing.symbol || '$';
                const locale = cfg.currency === 'INR' ? 'en-IN' : 'en-US';
                const annualStr = `${sym}${Number(cfg.pricing.certification_year).toLocaleString(locale)}`;
                const trialStr = `${sym}${Number(cfg.pricing.trial_pass).toLocaleString(locale)}`;
                const hourlyStr = `${sym}${Number(cfg.pricing.hourly_rate).toLocaleString(locale)}`;
                annualPriceEls.forEach(el => { el.textContent = annualStr; });
                trialCtaEls.forEach(el => { el.textContent = `Book 3-Day Trial — ${trialStr}`; });
                trialPriceEls.forEach(el => { el.textContent = trialStr; });
                hourlyRateEls.forEach(el => { el.textContent = hourlyStr; });
            })
            .catch(() => {});
    }
});
