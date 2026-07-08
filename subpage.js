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

    // 2. Profile Dropdown Toggle
    const profileTriggerBtn = document.getElementById('profile-trigger-btn');
    const dropdown = document.querySelector('.profile-dropdown-content');

    if (profileTriggerBtn && dropdown) {
        profileTriggerBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            dropdown.classList.toggle('show');
        });

        document.addEventListener('click', () => {
            dropdown.classList.remove('show');
        });
    }

    // 3. User Authentication Sync
    const headerLogoutBtn = document.getElementById('header-logout-btn');
    const headerLoginTrigger = document.getElementById('header-login-trigger');
    const loggedOutActions = document.getElementById('logged-out-actions');
    const userProfileMenu = document.getElementById('user-profile-menu');
    const headerUsername = document.getElementById('header-username');

    // Load auth status
    const isLoggedIn = localStorage.getItem('isLoggedIn') === 'true';
    if (isLoggedIn) {
        if (loggedOutActions) loggedOutActions.style.display = 'none';
        if (userProfileMenu) userProfileMenu.style.display = 'block';
        if (headerUsername) {
            headerUsername.textContent = localStorage.getItem('username') || 'Student';
        }
    } else {
        if (loggedOutActions) loggedOutActions.style.display = 'flex';
        if (userProfileMenu) userProfileMenu.style.display = 'none';
    }

    if (headerLogoutBtn) {
        headerLogoutBtn.addEventListener('click', (e) => {
            e.preventDefault();
            localStorage.setItem('isLoggedIn', 'false');
            window.location.reload();
        });
    }

    if (headerLoginTrigger) {
        headerLoginTrigger.addEventListener('click', () => {
            window.location.href = 'index.html?showLogin=true';
        });
    }
});
