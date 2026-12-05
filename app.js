/* Interactive Prototype Logic - Dhwani Dance School */

document.addEventListener('DOMContentLoaded', () => {
    
    // Global User State
    const userState = {
        name: '',
        email: '',
        timezone: '',
        selectedSlots: [],
        selectedPlanName: '3-Day Pass',
        selectedPlanPrice: '$50.00',
        currentStep: 1
    };

    function callAPI(endpoint, options = {}) {
        const apiBase = window.API_BASE_URL || '';
        options.credentials = 'include';
        const url = endpoint.startsWith('http') ? endpoint : `${apiBase}${endpoint}`;

        return fetch(url, options).then(async res => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                if (res.status === 409) {
                    throw new Error(data.error || 'This slot is already booked. Please choose another slot.');
                }
                throw new Error(data.error || `API returned HTTP error ${res.status}`);
            }
            return data;
        });
    }

    // Fetch and parse course_data.csv on startup
    let localCourses = [];
    fetch('course_data.csv')
        .then(response => response.text())
        .then(csvText => {
            const lines = csvText.split('\n');
            for (let i = 1; i < lines.length; i++) {
                const line = lines[i].trim();
                if (!line) continue;
                const columns = line.split(',');
                if (columns.length >= 3) {
                    localCourses.push({
                        name: columns[0].trim(),
                        duration: columns[1].trim(),
                        fee: columns[2].trim()
                    });
                }
            }
            populateLocalCoursesDropdown();
        })
        .catch(err => {
            console.warn("Could not load local courses from CSV, falling back to defaults.", err);
        });

    function populateLocalCoursesDropdown() {
        const localSelect = document.getElementById('local-course-select');
        if (!localSelect) return;
        localSelect.innerHTML = '';
        localCourses.forEach((course, index) => {
            const opt = document.createElement('option');
            opt.value = index;
            opt.textContent = `${course.name} - $${parseFloat(course.fee).toLocaleString()}`;
            localSelect.appendChild(opt);
        });
        
        localSelect.addEventListener('change', () => {
            const passLocal = document.getElementById('pass-local');
            if ((userState.selectedPlanName && userState.selectedPlanName.includes('Local')) || (passLocal && passLocal.classList.contains('active'))) {
                updateLocalSelection();
            }
        });
    }

    function updateLocalSelection() {
        const localSelect = document.getElementById('local-course-select');
        if (!localSelect || localCourses.length === 0) return;
        const selectedIdx = localSelect.value;
        const course = localCourses[selectedIdx];
        
        userState.selectedPlanName = course.name;
        userState.selectedPlanPrice = `$${parseFloat(course.fee).toLocaleString()}`;
        
        checkoutAmountDisplay.textContent = `$${parseFloat(course.fee).toLocaleString()}`;
        submitPaymentBtn.innerHTML = `<i class="fa-solid fa-shield-halved"></i> Book Course ($${parseFloat(course.fee).toLocaleString()})`;
    }

    // DOM Elements
    const modalBackdrop = document.getElementById('modal-backdrop');
    const modalCloseBtn = document.getElementById('modal-close-btn');
    const openBookingTriggers = document.querySelectorAll('.open-booking-trigger');
    
    // Auth UI Header Elements
    const loggedOutActions = document.getElementById('logged-out-actions');
    const userProfileMenu = document.getElementById('user-profile-menu');
    const profileTriggerBtn = document.getElementById('profile-trigger-btn');
    const headerUsername = document.getElementById('header-username');
    const headerLogoutBtn = document.getElementById('header-logout-btn');
    const headerLoginTrigger = document.getElementById('header-login-trigger');
    const dropdownDashLink = document.getElementById('dropdown-dash-link');

    // Login Modal Elements
    const loginModalBackdrop = document.getElementById('login-modal-backdrop');
    const loginModalCloseBtn = document.getElementById('login-modal-close-btn');
    const loginForm = document.getElementById('login-form');
    const loginSpinner = document.getElementById('login-spinner');

    // Theme Toggle Elements
    const themeToggleBtn = document.getElementById('theme-toggle-btn');
    const themeIcon = document.getElementById('theme-icon');

    // Modal Steps
    const stepIndicators = [
        document.getElementById('step-1-indicator'),
        document.getElementById('step-2-indicator'),
        document.getElementById('step-3-indicator'),
        document.getElementById('step-4-indicator')
    ];
    const stepLines = [
        document.getElementById('line-1'),
        document.getElementById('line-2'),
        document.getElementById('line-3')
    ];
    const stepContents = [
        document.getElementById('step-1-content'),
        document.getElementById('step-2-content'),
        document.getElementById('step-3-content'),
        document.getElementById('step-4-content')
    ];

    // STEP 1 Elements (OAuth)
    const googleSignInContainer = document.getElementById('google-signin-container');
    const authSpinner = document.getElementById('auth-spinner');

    // STEP 2 Elements (Booking)
    const clientTimezoneText = document.getElementById('client-timezone');
    const daysWrapper = document.getElementById('days-wrapper');
    const slotsWrapper = document.getElementById('slots-wrapper');
    const confirmBookingBtn = document.getElementById('confirm-booking-btn');
    const backToStep1 = document.getElementById('back-to-step-1');

    // STEP 3 Elements (Checkout)
    const priceOptions = document.querySelectorAll('.pricing-card-option');
    const submitPaymentBtn = document.getElementById('submit-payment-btn');
    const checkoutAmountDisplay = document.getElementById('checkout-amount-display');
    const paymentSpinner = document.getElementById('payment-spinner');
    const paymentLoadingText = document.getElementById('payment-loading-text');
    const backToStep2 = document.getElementById('back-to-step-2');
    const whatsappConsent = document.getElementById('whatsapp-consent');

    // STEP 4 Elements (Success webhooks)
    const webhookOnScreen = document.getElementById('webhook-on-screen');
    const webhookEmail = document.getElementById('webhook-email');
    const webhookWhatsapp = document.getElementById('webhook-whatsapp');
    const waWebhookDescription = document.getElementById('wa-webhook-description');
    const mockEmailDevice = document.getElementById('mock-email-device');
    const mockWhatsappDevice = document.getElementById('mock-whatsapp-device');
    const redirectCounter = document.getElementById('redirect-counter');
    const countdownProgress = document.getElementById('countdown-progress');
    const bypassRedirectBtn = document.getElementById('bypass-redirect-btn');
    const webhookEmailVal = document.getElementById('webhook-email-val');

    // Dashboard Elements
    const memberDashboard = document.getElementById('member-dashboard');
    const dashUsername = document.getElementById('dash-username');
    const dashDay = document.getElementById('dash-day');
    const dashTime = document.getElementById('dash-time');
    const dashTz = document.getElementById('dash-tz');
    const dashPlanName = document.getElementById('dash-plan-name');
    const dashPlanPrice = document.getElementById('dash-plan-price');
    const upgradePromoBox = document.getElementById('upgrade-promo-box');


    /* --- THEME MANAGER (DARK / LIGHT TOGGLE) --- */
    
    // Initialize Theme state
    const savedTheme = localStorage.getItem('theme') || 'dark';
    if (savedTheme === 'light') {
        document.body.classList.add('light-theme');
        themeIcon.className = 'fa-solid fa-sun';
    } else {
        document.body.classList.remove('light-theme');
        themeIcon.className = 'fa-solid fa-moon';
    }

    // Toggle click handler
    themeToggleBtn.addEventListener('click', () => {
        const isLight = document.body.classList.toggle('light-theme');
        if (isLight) {
            themeIcon.className = 'fa-solid fa-sun';
            localStorage.setItem('theme', 'light');
        } else {
            themeIcon.className = 'fa-solid fa-moon';
            localStorage.setItem('theme', 'dark');
        }
    });


    /* --- USER SESSION SESSIONS MANAGER --- */

    // Load active session from storage
    let activeSession = null;
    try {
        activeSession = JSON.parse(localStorage.getItem('userSession'));
    } catch(e) {
        activeSession = null;
    }

    // Update login status and UI displays
    function updateAuthUI(session) {
        const canAccessDashboard = !!(session && (session.role === 'admin' || session.role === 'trainer' || session.has_paid));
        document.querySelectorAll('[data-dashboard-nav]').forEach(el => {
            el.style.display = canAccessDashboard ? '' : 'none';
        });
        if (session) {
            if (loggedOutActions) loggedOutActions.classList.add('hidden');
            if (userProfileMenu) userProfileMenu.classList.remove('hidden');
            if (headerUsername) headerUsername.textContent = session.name.split(' ')[0] || session.name;
            
            // Populating student dashboard details
            if (dashUsername) dashUsername.textContent = session.name.split(' ')[0] || session.name;
            if (dashDay) {
                if (session.slots && session.slots.length > 0) {
                    dashDay.innerHTML = session.slots.map(s => {
                        const d = new Date(s.date);
                        return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
                    }).join(', ');
                } else if (session.date) {
                    dashDay.textContent = session.date.split(',').slice(0, 2).join(',');
                }
            }
            if (dashTime) {
                if (session.slots && session.slots.length > 0) {
                    dashTime.innerHTML = session.slots.map(s => s.time).join('<br>');
                } else if (session.time) {
                    dashTime.textContent = session.time;
                }
            }
            if (dashTz) dashTz.textContent = getTimeZoneAbbreviation(session.timezone);
            if (dashPlanName) dashPlanName.textContent = session.planName || '3-Day Pass';
            if (dashPlanPrice) dashPlanPrice.textContent = session.planPrice || '$50.00';

            if (session.planName && session.planName.includes('Certification')) {
                const dashStatus = document.getElementById('dash-status-text');
                if (dashStatus) dashStatus.textContent = 'Certification Pass Active';
                if (upgradePromoBox) upgradePromoBox.classList.add('hidden');
            } else {
                const dashStatus = document.getElementById('dash-status-text');
                if (dashStatus) dashStatus.textContent = '3-Day Pass Active';
                if (upgradePromoBox) upgradePromoBox.classList.remove('hidden');
            }

            if (memberDashboard) memberDashboard.classList.toggle('hidden', !canAccessDashboard);
        } else {
            if (loggedOutActions) loggedOutActions.classList.remove('hidden');
            if (userProfileMenu) userProfileMenu.classList.add('hidden');
            if (memberDashboard) memberDashboard.classList.add('hidden');
        }
    }

    // Run UI layout check initially and sync with server session
    updateAuthUI(activeSession);
    callAPI('/api/user-session')
        .then(data => {
            if (data.logged_in && data.user) {
                const synced = {
                    name: data.user.name,
                    email: data.user.email,
                    role: data.user.role || 'learner',
                    has_paid: !!data.user.has_paid,
                    timezone: (activeSession && activeSession.timezone) || Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York'
                };
                localStorage.setItem('userSession', JSON.stringify(synced));
                activeSession = synced;
                updateAuthUI(synced);
            } else {
                localStorage.removeItem('userSession');
                activeSession = null;
                updateAuthUI(null);
            }
        })
        .catch(() => {});

    function applySeatsUI(seats) {
        if (!seats) return;
        const label = seats.is_full
            ? `0 / ${seats.max_seats} Seats Available — Cohort Full`
            : `${seats.seats_remaining} / ${seats.max_seats} Seats Available (${seats.seats_taken} Filled)`;
        document.querySelectorAll('[data-seats-badge]').forEach(el => {
            el.textContent = label;
        });
        if (seats.is_full) {
            if (confirmBookingBtn) {
                confirmBookingBtn.disabled = true;
                confirmBookingBtn.textContent = 'All 8 Annual Seats Filled';
            }
            if (submitPaymentBtn) {
                submitPaymentBtn.disabled = true;
                submitPaymentBtn.textContent = 'All 8 Annual Seats Filled';
            }
        }
    }

    let _configPromise = null;
    function getAppConfig() {
        if (!_configPromise) {
            _configPromise = callAPI('/api/config').catch(err => {
                _configPromise = null;
                throw err;
            });
        }
        return _configPromise;
    }

    getAppConfig()
        .then(cfg => {
            if (cfg && cfg.seats) applySeatsUI(cfg.seats);
        })
        .catch(() => {});

    // Profile Trigger -> open Dashboard only if trial/course booked (or trainer/admin); else Book Trial
    if (profileTriggerBtn && userProfileMenu) {
        profileTriggerBtn.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const role = activeSession && activeSession.role;
            if (role === 'admin') window.location.href = 'admin.html';
            else if (role === 'trainer' || (activeSession && activeSession.has_paid)) window.location.href = 'dashboard.html';
            else window.location.href = 'register.html';
        });
    }

    // Close Dropdowns on outside click
    document.addEventListener('click', () => {
        if (userProfileMenu) userProfileMenu.classList.remove('open');
    });

    // Handle scroll on dashboard dropdown link click
    if (dropdownDashLink && userProfileMenu && memberDashboard) {
        dropdownDashLink.addEventListener('click', (e) => {
            e.preventDefault();
            userProfileMenu.classList.remove('open');
            memberDashboard.scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
    }

    // Log out Trigger
    if (headerLogoutBtn) {
        headerLogoutBtn.addEventListener('click', (e) => {
            e.preventDefault();
            callAPI('/api/logout', { method: 'POST' }).catch(() => {});
            localStorage.removeItem('userSession');
            activeSession = null;
            updateAuthUI(null);
            window.scrollTo({ top: 0, behavior: 'smooth' });
        });
    }


    /* --- LOGIN MODAL LOGIC (GOOGLE SIGN-IN) --- */
    const modalGoogleSignInContainer = document.getElementById('modal-google-signin-container');

    function handleModalGoogleCredential(response) {
        if (loginSpinner) loginSpinner.classList.remove('hidden');
        callAPI('/api/google-auth', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id_token: response.credential })
        })
        .then(data => {
            if (loginSpinner) loginSpinner.classList.add('hidden');
            if (loginModalBackdrop) loginModalBackdrop.classList.remove('active');

            const role = data.user.role || 'learner';
            const sessionData = {
                name: data.user.name,
                email: data.user.email,
                role: role,
                timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York'
            };
            localStorage.setItem('userSession', JSON.stringify(sessionData));
            activeSession = sessionData;
            updateAuthUI(sessionData);

            if (role === 'admin') {
                window.location.href = 'admin.html';
            } else if (role === 'learner' && !data.user.has_paid) {
                window.location.href = 'register.html';
            } else {
                window.location.href = 'dashboard.html';
            }
        })
        .catch(err => {
            if (loginSpinner) loginSpinner.classList.add('hidden');
            alert(err.message || 'Google Sign-In failed. Please try again.');
        });
    }

    let modalGisInitialized = false;
    function initModalGoogleSignIn() {
        if (!modalGoogleSignInContainer) return;
        if (!window.google) {
            setTimeout(initModalGoogleSignIn, 500);
            return;
        }
        if (modalGisInitialized) return;
        modalGisInitialized = true;
        getAppConfig()
            .then(config => {
                if (!config.google_client_id) {
                    modalGisInitialized = false;
                    return;
                }
                modalGoogleSignInContainer.innerHTML = '';
                google.accounts.id.initialize({
                    client_id: config.google_client_id,
                    callback: handleModalGoogleCredential
                });
                google.accounts.id.renderButton(
                    modalGoogleSignInContainer,
                    { theme: "filled_black", size: "large", shape: "pill", text: "signin_with", width: "240" }
                );
                const modalGoogleSignUpContainer = document.getElementById('modal-google-signup-container');
                if (modalGoogleSignUpContainer) {
                    modalGoogleSignUpContainer.innerHTML = '';
                    google.accounts.id.renderButton(
                        modalGoogleSignUpContainer,
                        { theme: "outline", size: "large", shape: "pill", text: "signup_with", width: "240" }
                    );
                }
            })
            .catch(err => console.error("Failed to load Google Sign-In config:", err));
    }

    if (loginModalBackdrop && new URLSearchParams(window.location.search).get('showLogin') === 'true' && !activeSession) {
        loginModalBackdrop.classList.add('active');
        initModalGoogleSignIn();
    }

    const modalPasswordLoginForm = document.getElementById('modal-password-login-form');
    if (modalPasswordLoginForm) {
        modalPasswordLoginForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const email = document.getElementById('modal-login-email').value.trim();
            const password = document.getElementById('modal-login-password').value;
            if (loginSpinner) loginSpinner.classList.remove('hidden');
            callAPI('/api/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email, password })
            })
            .then(data => {
                if (loginSpinner) loginSpinner.classList.add('hidden');
                if (loginModalBackdrop) loginModalBackdrop.classList.remove('active');
                const role = data.user.role || 'learner';
                const sessionData = {
                    name: data.user.name,
                    email: data.user.email,
                    role: role,
                    has_paid: !!data.user.has_paid,
                    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York'
                };
                localStorage.setItem('userSession', JSON.stringify(sessionData));
                activeSession = sessionData;
                updateAuthUI(sessionData);
                if (role === 'admin') window.location.href = 'admin.html';
                else if (role === 'learner' && !data.user.has_paid) window.location.href = 'register.html';
                else window.location.href = 'dashboard.html';
            })
            .catch(err => {
                if (loginSpinner) loginSpinner.classList.add('hidden');
                alert(err.message || 'Invalid email or password.');
            });
        });
    }

    if (headerLoginTrigger) {
        headerLoginTrigger.addEventListener('click', () => {
            if (loginModalBackdrop) {
                loginModalBackdrop.classList.add('active');
                initModalGoogleSignIn();
            } else {
                window.location.href = 'dashboard.html';
            }
        });
    }

    if (loginModalCloseBtn && loginModalBackdrop) {
        loginModalCloseBtn.addEventListener('click', () => {
            loginModalBackdrop.classList.remove('active');
        });
    }

    if (loginModalBackdrop) {
        loginModalBackdrop.addEventListener('click', (e) => {
            if (e.target === loginModalBackdrop) loginModalBackdrop.classList.remove('active');
        });
    }


    /* --- FAQ ACCORDION LOGIC --- */
    
    const faqQuestions = document.querySelectorAll('.faq-question');
    faqQuestions.forEach(question => {
        question.addEventListener('click', () => {
            const faqItem = question.parentElement;
            const faqAnswer = faqItem.querySelector('.faq-answer');
            const isActive = faqItem.classList.contains('active');
            
            // Close all active FAQs
            document.querySelectorAll('.faq-item').forEach(item => {
                item.classList.remove('active');
                const answer = item.querySelector('.faq-answer');
                if (answer) answer.style.maxHeight = null;
            });

            if (!isActive) {
                faqItem.classList.add('active');
                if (faqAnswer) faqAnswer.style.maxHeight = faqAnswer.scrollHeight + 'px';
            }
        });
    });


    /* --- REGISTRATION MODAL / PAGE CONTROLLER (STEP-BY-STEP) --- */
    
    if (googleSignInContainer && confirmBookingBtn && submitPaymentBtn) {
        
        const openModal = () => {
            if (modalBackdrop) modalBackdrop.classList.add('active');
            navigateToStep(1);
        };

        const closeModal = () => {
            if (modalBackdrop) modalBackdrop.classList.remove('active');
        };

        if (openBookingTriggers) {
            openBookingTriggers.forEach(btn => btn.addEventListener('click', openModal));
        }
        if (modalCloseBtn) {
            modalCloseBtn.addEventListener('click', closeModal);
        }
        
        if (modalBackdrop) {
            modalBackdrop.addEventListener('click', (e) => {
                if (e.target === modalBackdrop) closeModal();
            });
        }

        function navigateToStep(stepNum) {
            userState.currentStep = stepNum;
            
            stepContents.forEach((content, index) => {
                if (content) {
                    if (index === stepNum - 1) {
                        content.classList.remove('hidden');
                        content.classList.add('active');
                    } else {
                        content.classList.add('hidden');
                        content.classList.remove('active');
                    }
                }
            });

            stepIndicators.forEach((indicator, index) => {
                if (indicator) {
                    if (index < stepNum) {
                        indicator.classList.add('active');
                    } else {
                        indicator.classList.remove('active');
                    }
                }
            });

            stepLines.forEach((line, index) => {
                if (line) {
                    if (index < stepNum - 1) {
                        line.classList.add('active');
                    } else {
                        line.classList.remove('active');
                    }
                }
            });

            if (stepNum === 2) {
                setupSmartScheduler();
            }
        }

        // STEP 1: Google GIS (Google Identity Services SDK authentication)
        window.handleGoogleCredential = (response) => {
            if (authSpinner) authSpinner.classList.remove('hidden');
            
            callAPI('/api/google-auth', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id_token: response.credential })
            })
            .then(data => {
                if (authSpinner) authSpinner.classList.add('hidden');
                
                // Set authenticated details
                userState.name = data.user.name;
                userState.email = data.user.email;
                userState.role = data.user.role || 'learner';
                if (webhookEmailVal) webhookEmailVal.textContent = data.user.email;
                
                // Cache session data
                const sessionData = {
                    name: data.user.name,
                    email: data.user.email,
                    role: data.user.role || 'learner',
                    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York'
                };
                localStorage.setItem('userSession', JSON.stringify(sessionData));
                activeSession = sessionData;
                updateAuthUI(sessionData);
                
                if (userState.role === 'admin') {
                    window.location.href = 'admin.html';
                } else if (userState.role === 'trainer' || data.user.has_paid) {
                    window.location.href = 'dashboard.html';
                } else {
                    navigateToStep(2);
                }
            })
            .catch(err => {
                if (authSpinner) authSpinner.classList.add('hidden');
                alert(err.message || 'Google Auth verification failed. Please try again.');
            });
        };

        function initGoogleSignIn() {
            if (!googleSignInContainer) return;
            if (!window.google) {
                setTimeout(initGoogleSignIn, 200);
                return;
            }
            getAppConfig()
                .then(config => {
                    if (!config.google_client_id) {
                        console.error("GOOGLE_CLIENT_ID is not configured on backend.");
                        return;
                    }
                    google.accounts.id.initialize({
                        client_id: config.google_client_id,
                        callback: window.handleGoogleCredential
                    });
                    const googleSignUpContainer = document.getElementById('google-signup-container');
                    if (googleSignUpContainer) {
                        googleSignUpContainer.innerHTML = '';
                        google.accounts.id.renderButton(
                            googleSignUpContainer,
                            { theme: "filled_black", size: "large", shape: "pill", text: "signup_with", width: "240" }
                        );
                    }
                    googleSignInContainer.innerHTML = '';
                    google.accounts.id.renderButton(
                        googleSignInContainer,
                        { theme: "outline", size: "large", shape: "pill", text: "signin_with", width: "240" }
                    );
                })
                .catch(err => {
                    console.error("Failed to load backend client config", err);
                });
        }

        // Load GIS Button immediately
        initGoogleSignIn();

        // Toggle between Sign Up and Sign In views inside Step 1
        const regSignupView = document.getElementById('reg-signup-view');
        const regSigninView = document.getElementById('reg-signin-view');
        const showRegSigninBtn = document.getElementById('show-reg-signin-btn');
        const showRegSignupBtn = document.getElementById('show-reg-signup-btn');
        if (showRegSigninBtn && regSignupView && regSigninView) {
            showRegSigninBtn.addEventListener('click', () => {
                regSignupView.classList.add('hidden');
                regSigninView.classList.remove('hidden');
            });
        }
        if (showRegSignupBtn && regSignupView && regSigninView) {
            showRegSignupBtn.addEventListener('click', () => {
                regSigninView.classList.add('hidden');
                regSignupView.classList.remove('hidden');
            });
        }

        const regPasswordLoginForm = document.getElementById('reg-password-login-form');
        if (regPasswordLoginForm) {
            regPasswordLoginForm.addEventListener('submit', (e) => {
                e.preventDefault();
                const email = document.getElementById('reg-login-email').value.trim();
                const password = document.getElementById('reg-login-password').value;
                if (authSpinner) authSpinner.classList.remove('hidden');
                callAPI('/api/login', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ email, password })
                })
                .then(data => {
                    if (authSpinner) authSpinner.classList.add('hidden');
                    const role = data.user.role || 'learner';
                    userState.name = data.user.name;
                    userState.email = data.user.email;
                    userState.role = role;
                    if (webhookEmailVal) webhookEmailVal.textContent = data.user.email;
                    const sessionData = {
                        name: data.user.name,
                        email: data.user.email,
                        role: role,
                        has_paid: !!data.user.has_paid,
                        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York'
                    };
                    localStorage.setItem('userSession', JSON.stringify(sessionData));
                    activeSession = sessionData;
                    updateAuthUI(sessionData);
                    if (role === 'admin') window.location.href = 'admin.html';
                    else if (role === 'trainer' || data.user.has_paid) window.location.href = 'dashboard.html';
                    else navigateToStep(2);
                })
                .catch(err => {
                    if (authSpinner) authSpinner.classList.add('hidden');
                    alert(err.message || 'Invalid email or password.');
                });
            });
        }

        let visitorCountry = '';
        let visitorCurrency = 'USD';
        let visitorPricing = { symbol: '$', trial_pass: 50, certification_year: 2999, hourly_rate: 19.22 };
        const EURO_SET = new Set(['EU','AT','BE','HR','CY','EE','FI','FR','DE','GR','IE','IT','LV','LT','LU','MT','NL','PT','SK','SI','ES']);
        const bookingCountrySelect = document.getElementById('booking-country-select');

        function formatVisitorAmount(amount) {
            const sym = visitorPricing.symbol || '$';
            if (visitorCurrency === 'INR') {
                return `₹${Number(amount).toLocaleString('en-IN')}`;
            }
            return `${sym}${Number(amount).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
        }

        function updateSubmitPaymentButtonLabel(displayAmt, currCode) {
            if (!submitPaymentBtn || submitPaymentBtn.disabled) return;
            submitPaymentBtn.innerHTML = `<i class="fa-solid fa-shield-halved"></i> Book Your Slot — ${displayAmt} (${currCode})`;
        }

        function applyVisitorPricingUI() {
            const isINR = visitorCurrency === 'INR';
            const trialLabel = isINR
                ? `${formatVisitorAmount(visitorPricing.trial_pass)} (₹999/hr)`
                : formatVisitorAmount(visitorPricing.trial_pass);
            const certLabel = `${formatVisitorAmount(visitorPricing.certification_year)}${isINR ? ' (Annual)' : ''}`;
            priceOptions.forEach(card => {
                const span = card.querySelector('span');
                if (!span) return;
                if (card.dataset.price === '50') span.textContent = trialLabel;
                if (card.dataset.price === '2999') span.textContent = certLabel;
            });
            const activeCard = document.querySelector('.pricing-card-option.active');
            const p = activeCard ? activeCard.dataset.price : '50';
            const amt = p === '2999' ? visitorPricing.certification_year : visitorPricing.trial_pass;
            const displayAmt = appliedPromoCode ? '₹1.00' : formatVisitorAmount(amt);
            const currCode = appliedPromoCode ? 'INR' : visitorCurrency;
            userState.selectedPlanPrice = displayAmt;
            if (checkoutAmountDisplay) checkoutAmountDisplay.textContent = displayAmt;
            updateSubmitPaymentButtonLabel(displayAmt, currCode);
        }

        function syncCountryDropdown(cc, realIpCc) {
            if (!bookingCountrySelect) return;
            if (realIpCc && realIpCc !== 'IN') {
                const inOpt = bookingCountrySelect.querySelector('option[value="IN"]');
                if (inOpt) inOpt.remove();
            }
            if (!cc) return;
            const upper = cc.toUpperCase();
            if (EURO_SET.has(upper)) bookingCountrySelect.value = 'EU';
            else if (['IN','US','CA','GB','AU','AE','SG'].includes(upper)) bookingCountrySelect.value = upper;
            else bookingCountrySelect.value = 'OTHER';
        }

        if (bookingCountrySelect) {
            bookingCountrySelect.addEventListener('change', () => {
                visitorCountry = bookingCountrySelect.value;
                callAPI(`/api/config?country=${encodeURIComponent(visitorCountry)}`)
                    .then(cfg => {
                        if (cfg && cfg.currency) {
                            visitorCurrency = cfg.currency;
                            if (cfg.pricing) visitorPricing = cfg.pricing;
                            applyVisitorPricingUI();
                        }
                    })
                    .catch(() => {});
            });
        }

        getAppConfig()
            .then(cfg => {
                if (cfg && cfg.country) {
                    visitorCountry = cfg.country;
                    syncCountryDropdown(cfg.country, cfg.visitor_country || '');
                }
                if (cfg && cfg.currency) {
                    visitorCurrency = cfg.currency;
                    if (cfg.pricing) visitorPricing = cfg.pricing;
                    applyVisitorPricingUI();
                }
                if (cfg && cfg.seats) applySeatsUI(cfg.seats);
            })
            .catch(() => {});

        let currentCalendarYear = new Date().getFullYear();
        let currentCalendarMonth = new Date().getMonth();
        let selectedCalendarDate = new Date();

        // Verify real server session before jumping to Step 2
        callAPI('/api/user-session')
            .then(data => {
                if (data.logged_in && data.user) {
                    userState.name = data.user.name;
                    userState.email = data.user.email;
                    userState.role = data.user.role || 'learner';
                    if (webhookEmailVal) webhookEmailVal.textContent = data.user.email;
                    navigateToStep(2);
                } else {
                    localStorage.removeItem('userSession');
                    activeSession = null;
                    updateAuthUI(null);
                    navigateToStep(1);
                }
            })
            .catch(() => {});

        // STEP 2: Timezone and dynamic scheduling slot database checking
        if (backToStep1) {
            backToStep1.addEventListener('click', () => navigateToStep(1));
        }

        function setupSmartScheduler() {
            const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York';
            userState.timezone = tz;
            if (clientTimezoneText) clientTimezoneText.textContent = `${tz} (${getTimeZoneAbbreviation(tz)})`;

            // Bind month navigators
            const prevMonthBtn = document.getElementById('prev-month-btn');
            const nextMonthBtn = document.getElementById('next-month-btn');
            
            if (prevMonthBtn) {
                prevMonthBtn.onclick = (e) => {
                    e.preventDefault();
                    adjustCalendarMonth(-1);
                };
            }
            if (nextMonthBtn) {
                nextMonthBtn.onclick = (e) => {
                    e.preventDefault();
                    adjustCalendarMonth(1);
                };
            }

            renderCalendarWidget();
            renderSelectedSlotsPanel();
        }

        function adjustCalendarMonth(offset) {
            const tempDate = new Date(currentCalendarYear, currentCalendarMonth + offset, 1);
            const today = new Date();
            const minDate = new Date(today.getFullYear(), today.getMonth(), 1);
            const maxDate = new Date(today.getFullYear(), today.getMonth() + 2, 0); // Current + Next Month

            if (tempDate >= minDate && tempDate <= maxDate) {
                currentCalendarYear = tempDate.getFullYear();
                currentCalendarMonth = tempDate.getMonth();
                renderCalendarWidget();
            }
        }

        function renderCalendarWidget() {
            const monthNames = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
            const monthTitle = document.getElementById('calendar-month-title');
            if (monthTitle) {
                monthTitle.textContent = `${monthNames[currentCalendarMonth]} ${currentCalendarYear}`;
            }

            const daysGrid = document.getElementById('calendar-days-grid');
            if (!daysGrid) return;
            daysGrid.innerHTML = '';

            const firstDayIndex = new Date(currentCalendarYear, currentCalendarMonth, 1).getDay();
            const totalDays = new Date(currentCalendarYear, currentCalendarMonth + 1, 0).getDate();
            const today = new Date();
            today.setHours(0,0,0,0);

            // Spacer offsets
            for (let i = 0; i < firstDayIndex; i++) {
                const emptyCell = document.createElement('div');
                daysGrid.appendChild(emptyCell);
            }

            // Month days rendering loop
            for (let day = 1; day <= totalDays; day++) {
                const dateObj = new Date(currentCalendarYear, currentCalendarMonth, day);
                const dayCell = document.createElement('button');
                dayCell.className = 'calendar-day-cell';
                dayCell.style.cssText = `
                    background: none;
                    border: 1px solid rgba(255,255,255,0.05);
                    color: var(--jasmine);
                    padding: 8px;
                    border-radius: 4px;
                    font-size: 0.85rem;
                    cursor: pointer;
                    display: flex;
                    flex-direction: column;
                    align-items: center;
                    justify-content: center;
                    position: relative;
                    font-family: 'Space Grotesk', sans-serif;
                `;

                dayCell.innerHTML = `<span>${day}</span>`;

                const isSunday = dateObj.getDay() === 0;
                if (isSunday) {
                    dayCell.style.color = 'var(--gold-bright)';
                }

                // Check standard date constraints: between today and end of next month
                const nextMonthEnd = new Date(today.getFullYear(), today.getMonth() + 2, 0);
                const isPast = dateObj < today;
                const isTooFar = dateObj > nextMonthEnd;

                if (isPast || isTooFar) {
                    dayCell.disabled = true;
                    dayCell.style.opacity = '0.15';
                    dayCell.style.cursor = 'not-allowed';
                    dayCell.style.borderColor = 'transparent';
                } else {
                    const isSelected = dateObj.toDateString() === selectedCalendarDate.toDateString();
                    if (isSelected) {
                        dayCell.style.background = 'var(--gold-bright)';
                        dayCell.style.color = '#000000';
                        dayCell.style.fontWeight = '700';
                    }

                    const hasSlotsChosen = userState.selectedSlots.some(s => s.date === dateObj.toDateString());
                    if (hasSlotsChosen && !isSelected) {
                        const dot = document.createElement('div');
                        dot.style.cssText = 'width: 4px; height: 4px; border-radius: 50%; background: var(--gold-bright); position: absolute; bottom: 3px;';
                        dayCell.appendChild(dot);
                    }

                    dayCell.onclick = (e) => {
                        e.preventDefault();
                        selectedCalendarDate = dateObj;
                        renderCalendarWidget();
                        fetchBookedSlotsAndRender(dateObj);
                    };
                }

                daysGrid.appendChild(dayCell);
            }

            fetchBookedSlotsAndRender(selectedCalendarDate);
        }

        function fetchBookedSlotsAndRender(dateObj) {
            if (slotsWrapper) {
                slotsWrapper.innerHTML = `<div style="color: var(--jasmine-dim); font-size:0.85rem;"><i class="fa-solid fa-spinner fa-spin" style="margin-right:8px;"></i>Checking availability...</div>`;
            }
            
            callAPI(`/api/check-slots?date=${encodeURIComponent(dateObj.toDateString())}`, {}, {
                booked_slots: []
            })
            .then(data => {
                const bookedSlots = data.booked_slots || [];
                renderSlotsForDate(dateObj, bookedSlots);
            })
            .catch(() => {
                renderSlotsForDate(dateObj, []);
            });
        }

        function renderSlotsForDate(dateObj, bookedSlots) {
            if (slotsWrapper) slotsWrapper.innerHTML = '';

            const isSunday = dateObj.getDay() === 0;
            let baseISTTimes = [];

            if (isSunday) {
                // Sunday: Fully open
                baseISTTimes = [
                    { hr: 10, min: 0, label: "10:00 AM IST" },
                    { hr: 11, min: 30, label: "11:30 AM IST" },
                    { hr: 13, min: 0, label: "01:00 PM IST" },
                    { hr: 14, min: 30, label: "02:30 PM IST" },
                    { hr: 16, min: 0, label: "04:00 PM IST" },
                    { hr: 17, min: 30, label: "05:30 PM IST" },
                    { hr: 19, min: 0, label: "07:00 PM IST" }
                ];
            } else {
                // Mon-Sat: Block 8 AM - 3 PM IST. Open from 3:30 PM IST onwards.
                baseISTTimes = [
                    { hr: 15, min: 30, label: "03:30 PM IST" },
                    { hr: 17, min: 0, label: "05:00 PM IST" },
                    { hr: 18, min: 30, label: "06:30 PM IST" },
                    { hr: 20, min: 0, label: "08:00 PM IST" }
                ];
            }

            baseISTTimes.forEach(time => {
                const dateStr = `${dateObj.getFullYear()}-${String(dateObj.getMonth()+1).padStart(2,'0')}-${String(dateObj.getDate()).padStart(2,'0')}`;
                const istISO = `${dateStr}T${String(time.hr).padStart(2,'0')}:${String(time.min).padStart(2,'0')}:00+05:30`;
                const istDateObj = new Date(istISO);

                const localTimeString = istDateObj.toLocaleTimeString('en-US', {
                    hour: '2-digit',
                    minute: '2-digit',
                    hour12: true
                });

                const isBooked = bookedSlots.includes(time.label);
                const isSelected = userState.selectedSlots.some(s => s.date === dateObj.toDateString() && s.istTime === time.label);

                const slotCard = document.createElement('div');
                slotCard.className = `slot-card ${isBooked ? 'disabled' : ''} ${isSelected ? 'selected' : ''}`;
                slotCard.style.cssText = `
                    padding: 10px;
                    border: 1px solid rgba(255,255,255,0.08);
                    border-radius: 6px;
                    cursor: pointer;
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    font-family: 'Space Grotesk', sans-serif;
                    background: ${isSelected ? 'var(--gold-bright)' : 'none'};
                    color: ${isSelected ? '#000000' : 'var(--jasmine)'};
                `;
                
                if (isBooked) {
                    slotCard.style.opacity = '0.35';
                    slotCard.style.cursor = 'not-allowed';
                    slotCard.style.borderColor = 'rgba(255,255,255,0.03)';
                    slotCard.innerHTML = `
                        <div style="font-weight:600; font-size:0.85rem; text-decoration: line-through; color: var(--jasmine-dim);">${localTimeString}</div>
                        <div style="font-size:0.7rem; color:var(--text-muted); margin-top:3px;">Booked</div>
                    `;
                } else {
                    slotCard.innerHTML = `
                        <div style="font-weight:600; font-size:0.85rem;">${localTimeString}</div>
                        <div style="font-size:0.7rem; opacity:0.8;">${getTimeZoneAbbreviation(userState.timezone)}</div>
                    `;
                    
                    slotCard.onclick = (e) => {
                        e.preventDefault();
                        handleSlotSelection(dateObj, localTimeString, time.label);
                    };
                }

                if (slotsWrapper) slotsWrapper.appendChild(slotCard);
            });
        }

        function handleSlotSelection(dateObj, localTime, istTime) {
            const dateStr = dateObj.toDateString();
            const existingIndex = userState.selectedSlots.findIndex(s => s.date === dateStr && s.istTime === istTime);

            if (existingIndex !== -1) {
                userState.selectedSlots.splice(existingIndex, 1);
            } else {
                if (userState.selectedSlots.length >= 3) {
                    alert("You have already selected 3 slots! Remove a slot from the panel to select a different one.");
                    return;
                }
                userState.selectedSlots.push({
                    date: dateStr,
                    time: localTime,
                    istTime: istTime
                });
            }

            renderCalendarWidget();
            renderSelectedSlotsPanel();
        }

        function renderSelectedSlotsPanel() {
            const countSpan = document.getElementById('selected-slots-count');
            if (countSpan) countSpan.textContent = userState.selectedSlots.length;

            const listContainer = document.getElementById('selected-slots-list');
            if (!listContainer) return;
            listContainer.innerHTML = '';

            if (userState.selectedSlots.length === 0) {
                listContainer.innerHTML = `<div style="color: var(--jasmine-dim); font-size: 0.85rem; font-style: italic;">No slots selected yet. Please pick 3 sessions from the calendar/slots below.</div>`;
                if (confirmBookingBtn) confirmBookingBtn.disabled = true;
                return;
            }

            userState.selectedSlots.forEach((slot, index) => {
                const card = document.createElement('div');
                card.style.cssText = `
                    display: flex;
                    align-items: center;
                    justify-content: space-between;
                    background: rgba(255,255,255,0.03);
                    border: 1px solid var(--border);
                    border-radius: 6px;
                    padding: 8px 12px;
                    font-size: 0.85rem;
                    font-family: 'Space Grotesk', sans-serif;
                `;
                
                const formattedDate = new Date(slot.date).toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' });
                
                card.innerHTML = `
                    <div>
                        <strong style="color: var(--gold-bright);">Slot ${index + 1}:</strong> 
                        <span style="color: var(--jasmine);">${formattedDate}</span> @ 
                        <span style="color: var(--jasmine-bright); font-weight:600;">${slot.time} (${getTimeZoneAbbreviation(userState.timezone)})</span>
                    </div>
                    <button style="background: none; border: none; color: #ff5252; cursor: pointer; padding: 4px; font-size: 0.95rem; display: flex; align-items: center; justify-content: center;" title="Remove Slot"><i class="fa-solid fa-circle-xmark"></i></button>
                `;

                card.querySelector('button').onclick = (e) => {
                    e.preventDefault();
                    userState.selectedSlots.splice(index, 1);
                    renderCalendarWidget();
                    renderSelectedSlotsPanel();
                };

                listContainer.appendChild(card);
            });

            if (confirmBookingBtn) {
                confirmBookingBtn.disabled = false;
                confirmBookingBtn.textContent = userState.selectedSlots.length === 3
                    ? 'Confirm Slots (3/3) →'
                    : `Confirm Slots (${userState.selectedSlots.length}/3)`;
            }
        }

        if (confirmBookingBtn) {
            confirmBookingBtn.addEventListener('click', () => {
                if (userState.selectedSlots.length !== 3) {
                    alert(`Please select 3 trial lesson slots to continue (${userState.selectedSlots.length}/3 selected).`);
                    return;
                }
                navigateToStep(3);
            });
        }

        let appliedPromoCode = '';
        const promoCodeInput = document.getElementById('promo-code-input');
        const applyPromoBtn = document.getElementById('apply-promo-btn');
        const promoStatusMsg = document.getElementById('promo-status-msg');

        if (applyPromoBtn && promoCodeInput) {
            applyPromoBtn.addEventListener('click', () => {
                const code = promoCodeInput.value.trim();
                if (!code) {
                    if (promoStatusMsg) {
                        promoStatusMsg.style.color = '#ff7b7b';
                        promoStatusMsg.textContent = 'Please enter a promo code.';
                    }
                    return;
                }
                callAPI('/api/apply-promo', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ email: userState.email, promo_code: code })
                })
                .then(res => {
                    appliedPromoCode = code;
                    if (checkoutAmountDisplay) checkoutAmountDisplay.textContent = '₹1.00';
                    userState.selectedPlanPrice = '₹1.00';
                    updateSubmitPaymentButtonLabel('₹1.00', 'INR');
                    if (promoStatusMsg) {
                        promoStatusMsg.style.color = '#8ce8a4';
                        promoStatusMsg.textContent = res.message || 'Promo applied! Total: ₹1.00';
                    }
                })
                .catch(err => {
                    appliedPromoCode = '';
                    applyVisitorPricingUI();
                    if (promoStatusMsg) {
                        promoStatusMsg.style.color = '#ff7b7b';
                        promoStatusMsg.textContent = err.message || 'Invalid promo code.';
                    }
                });
            });
        }

        // STEP 3: Secure Checkout
        priceOptions.forEach(card => {
            card.addEventListener('click', () => {
                priceOptions.forEach(opt => opt.classList.remove('active'));
                card.classList.add('active');
                
                const price = card.dataset.price;
                const name = card.dataset.name;
                
                if (price === '50') {
                    userState.selectedPlanName = name;
                    const displayAmt = appliedPromoCode ? '₹1.00' : formatVisitorAmount(visitorPricing.trial_pass);
                    userState.selectedPlanPrice = displayAmt;
                    if (checkoutAmountDisplay) checkoutAmountDisplay.textContent = displayAmt;
                    updateSubmitPaymentButtonLabel(displayAmt, appliedPromoCode ? 'INR' : visitorCurrency);
                } else if (price === '2999') {
                    userState.selectedPlanName = name;
                    const displayAmt = appliedPromoCode ? '₹1.00' : formatVisitorAmount(visitorPricing.certification_year);
                    userState.selectedPlanPrice = displayAmt;
                    if (checkoutAmountDisplay) checkoutAmountDisplay.textContent = displayAmt;
                    updateSubmitPaymentButtonLabel(displayAmt, appliedPromoCode ? 'INR' : visitorCurrency);
                }
            });
        });

        submitPaymentBtn.addEventListener('click', (e) => {
            e.preventDefault();
            const cardNameInput = document.getElementById('card-name');
            const cardName = (cardNameInput && cardNameInput.value.trim()) ? cardNameInput.value.trim() : userState.name;
            userState.name = cardName;
            
            if (paymentSpinner) paymentSpinner.classList.remove('hidden');
            if (paymentLoadingText) paymentLoadingText.textContent = "Locking slots & generating Razorpay order...";
            
            callAPI('/api/create-razorpay-order', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    name: userState.name,
                    email: userState.email,
                    slots: userState.selectedSlots,
                    timezone: userState.timezone,
                    plan_name: userState.selectedPlanName,
                    price: userState.selectedPlanPrice,
                    country: (bookingCountrySelect && bookingCountrySelect.value) || visitorCountry || '',
                    promo_code: appliedPromoCode || ''
                })
            })
            .then(data => {
                if (paymentLoadingText) paymentLoadingText.textContent = "Launching secure Razorpay portal...";
                
                // Sandbox bypass for mock configurations (prevents JavaScript errors in the browser when not locally hosting the server)
                if (data.order_id.startsWith('order_mock_')) {
                    setTimeout(() => {
                        verifyRazorpayPayment({
                            razorpay_order_id: data.order_id,
                            razorpay_payment_id: 'pay_mock_' + Date.now(),
                            razorpay_signature: 'sig_mock_' + Date.now()
                        });
                    }, 1200);
                    return;
                }

                // Initialize standard Razorpay overlay Checkout widget
                const options = {
                    key: data.key,
                    amount: data.amount,
                    currency: data.currency,
                    name: "Dhwani Dance School",
                    image: "https://dhwanidanceschool.com/dds-logo.png",
                    description: `Enrollment: ${userState.selectedPlanName}`,
                    order_id: data.order_id,
                    handler: function(response) {
                        verifyRazorpayPayment(response);
                    },
                    prefill: {
                        name: userState.name,
                        email: userState.email
                    },
                    notes: {
                        brand: "Dhwani Dance School",
                        website: "dhwanidanceschool.com"
                    },
                    theme: {
                        color: "#801a2b"
                    },
                    modal: {
                        ondismiss: function() {
                            if (paymentSpinner) paymentSpinner.classList.add('hidden');
                        }
                    }
                };
                const rzp = new window.Razorpay(options);
                rzp.open();
            })
            .catch(err => {
                if (paymentSpinner) paymentSpinner.classList.add('hidden');
                alert(err.message || 'Razorpay order creation failed. Please try again.');
            });
        });

        function verifyRazorpayPayment(paymentResponse) {
            if (paymentLoadingText) paymentLoadingText.textContent = "Verifying secure signatures...";
            
            callAPI('/api/verify-razorpay-payment', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    razorpay_order_id: paymentResponse.razorpay_order_id,
                    razorpay_payment_id: paymentResponse.razorpay_payment_id,
                    razorpay_signature: paymentResponse.razorpay_signature
                })
            })
            .then(data => {
                if (paymentSpinner) paymentSpinner.classList.add('hidden');
                navigateToStep(4);
                
                // Update final session states
                userState.name = data.booking.name;
                userState.email = data.booking.email;
                userState.timezone = data.booking.timezone;
                userState.selectedSlots = data.booking.slots;
                userState.selectedPlanName = data.booking.plan_name;
                userState.selectedPlanPrice = data.booking.price;

                runWebhooksPipeline();
            })
            .catch(err => {
                if (paymentSpinner) paymentSpinner.classList.add('hidden');
                alert(err.message || 'Signature verification failed. Please contact support.');
            });
        }


        /* STEP 4: Success Redirection & Webhooks Simulation */
        
        function runWebhooksPipeline() {
            // Reset webhooks visual states
            if (webhookOnScreen) webhookOnScreen.className = 'webhook-item pending';
            if (webhookEmail) webhookEmail.className = 'webhook-item pending';
            if (webhookWhatsapp) webhookWhatsapp.className = 'webhook-item pending';
            if (mockEmailDevice) mockEmailDevice.classList.add('hidden');
            if (mockWhatsappDevice) mockWhatsappDevice.classList.add('hidden');
            if (bypassRedirectBtn) bypassRedirectBtn.disabled = true;

            const isWhatsAppOptedIn = whatsappConsent ? whatsappConsent.checked : false;

            const emailToName = document.getElementById('email-to-name');
            const waToName = document.getElementById('wa-to-name');
            if (emailToName) emailToName.textContent = userState.name.split(' ')[0] || userState.name;
            if (waToName) waToName.textContent = userState.name.split(' ')[0] || userState.name;

            setTimeout(() => {
                if (webhookOnScreen) {
                    webhookOnScreen.className = 'webhook-item success';
                    const status = webhookOnScreen.querySelector('.webhook-status');
                    if (status) status.innerHTML = '✅';
                }
                
                setTimeout(() => {
                    if (webhookEmail) {
                        webhookEmail.className = 'webhook-item success';
                        webhookEmail.innerHTML = '✅ Email dispatch logs confirmed';
                    }
                    if (mockEmailDevice) mockEmailDevice.classList.remove('hidden');
                    
                    if (isWhatsAppOptedIn) {
                        setTimeout(() => {
                            if (webhookWhatsapp) {
                                webhookWhatsapp.className = 'webhook-item success';
                                webhookWhatsapp.innerHTML = '✅ SMS / WhatsApp webhook triggered';
                            }
                            if (mockWhatsappDevice) mockWhatsappDevice.classList.remove('hidden');
                            
                            setTimeout(() => {
                                if (bypassRedirectBtn) bypassRedirectBtn.disabled = false;
                                startCountdownRedirect();
                            }, 500);
                        }, 1000);
                    } else {
                        if (webhookWhatsapp) {
                            webhookWhatsapp.className = 'webhook-item';
                            webhookWhatsapp.innerHTML = '➖ WhatsApp notifications skipped';
                        }
                        setTimeout(() => {
                            if (bypassRedirectBtn) bypassRedirectBtn.disabled = false;
                            startCountdownRedirect();
                        }, 500);
                    }
                }, 1000);
            }, 800);
        }

        let redirectTimer = null;
        function startCountdownRedirect() {
            let width = 100;
            let secondsLeft = 5;
            const intervalTime = 50; 
            const stepWidth = 100 / (5000 / intervalTime);

            clearInterval(redirectTimer);
            
            redirectTimer = setInterval(() => {
                width -= stepWidth;
                if (countdownProgress) countdownProgress.style.width = `${Math.max(0, width)}%`;

                if (width % 20 === 0) {
                    secondsLeft = Math.ceil((width / 100) * 5);
                    if (redirectCounter) redirectCounter.textContent = Math.max(0, secondsLeft);
                }

                if (width <= 0) {
                    clearInterval(redirectTimer);
                    redirectToDashboard();
                }
            }, intervalTime);
        }

        if (bypassRedirectBtn) {
            bypassRedirectBtn.addEventListener('click', () => {
                clearInterval(redirectTimer);
                redirectToDashboard();
            });
        }

        function redirectToDashboard() {
            closeModal();
            
            // Define session object to save in localstorage
            const newSession = {
                name: userState.name,
                email: userState.email,
                role: userState.role || 'learner',
                has_paid: true,
                timezone: userState.timezone,
                slots: userState.selectedSlots,
                planName: userState.selectedPlanName,
                planPrice: userState.selectedPlanPrice
            };

            localStorage.setItem('userSession', JSON.stringify(newSession));
            activeSession = newSession;
            updateAuthUI(newSession);

            window.location.href = 'dashboard.html';
        }

        // CHECKOUT VERIFICATION PIPELINE ON LOAD
        function checkCheckoutStatus() {
            navigateToStep(1);
        }

        function getTimeZoneAbbreviation(timezoneString) {
            try {
                return new Intl.DateTimeFormat('en-US', { timeZoneName: 'short', timeZone: timezoneString })
                    .formatToParts(new Date())
                    .find(part => part.type === 'timeZoneName').value;
            } catch (e) {
                return 'GMT';
            }
        }

        // Initialize Checkout redirect validation checks
        checkCheckoutStatus();
    }


    /* CANVAS AUTOPLAY BRAND VIDEO SIMULATOR */
    
    const canvas = document.getElementById('video-canvas');
    const soundBtn = document.getElementById('sound-btn');
    if (canvas && soundBtn) {
    const ctx = canvas.getContext('2d');
    const heroAudio = document.getElementById('hero-audio');
    const soundIcon = document.getElementById('sound-icon');
    const soundText = document.getElementById('sound-text');
    let soundEnabled = false;

    function resizeCanvas() {
        const rect = canvas.getBoundingClientRect();
        canvas.width = rect.width * window.devicePixelRatio;
        canvas.height = rect.height * window.devicePixelRatio;
        ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
    }
    
    resizeCanvas();
    window.addEventListener('resize', resizeCanvas);

    let audioCtx = null;
    let tamburaOscillators = [];
    let tamburaGain = null;

    function playTamburaDrone() {
        try {
            audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            tamburaGain = audioCtx.createGain();
            tamburaGain.gain.setValueAtTime(0.04, audioCtx.currentTime);
            tamburaGain.connect(audioCtx.destination);

            const baseFreqs = [130.81, 196.00, 261.63, 65.41]; 
            baseFreqs.forEach((freq, idx) => {
                const osc = audioCtx.createOscillator();
                osc.type = idx % 2 === 0 ? 'triangle' : 'sine';
                osc.frequency.setValueAtTime(freq, audioCtx.currentTime);
                osc.detune.setValueAtTime((idx - 1.5) * 6, audioCtx.currentTime);
                osc.connect(tamburaGain);
                osc.start();
                tamburaOscillators.push(osc);
            });
        } catch (e) {
            console.error("Web Audio API not supported", e);
        }
    }

    function stopTamburaDrone() {
        if (audioCtx) {
            try {
                tamburaOscillators.forEach(osc => osc.stop());
                tamburaOscillators = [];
                audioCtx.close();
            } catch(e) {}
            audioCtx = null;
        }
    }

    soundBtn.addEventListener('click', () => {
        soundEnabled = !soundEnabled;
        if (soundEnabled) {
            playTamburaDrone();
            soundIcon.className = 'fa-solid fa-volume-high';
            soundText.textContent = 'Mute';
            soundBtn.style.background = 'var(--gold-gradient)';
            soundBtn.style.color = 'var(--text-dark)';
            if (document.body.classList.contains('light-theme')) {
                soundBtn.style.background = 'linear-gradient(135deg, var(--primary-light) 0%, var(--primary) 100%)';
                soundBtn.style.color = '#ffffff';
            }
        } else {
            stopTamburaDrone();
            soundIcon.className = 'fa-solid fa-volume-xmark';
            soundText.textContent = 'Tap for Sound';
            soundBtn.style.background = 'rgba(22, 9, 12, 0.85)';
            soundBtn.style.color = 'var(--text-white)';
            if (document.body.classList.contains('light-theme')) {
                soundBtn.style.background = 'rgba(255, 255, 255, 0.9)';
                soundBtn.style.color = 'var(--primary)';
            }
        }
    });

    const particles = [];
    const maxParticles = 65;
    let angle = 0;

    class Particle {
        constructor(x, y, radius, color, velocity) {
            this.x = x;
            this.y = y;
            this.radius = radius;
            this.color = color;
            this.velocity = velocity;
            this.alpha = 1;
            this.decay = Math.random() * 0.015 + 0.005;
        }

        draw() {
            ctx.save();
            ctx.globalAlpha = this.alpha;
            ctx.beginPath();
            ctx.arc(this.x, this.y, this.radius, 0, Math.PI * 2, false);
            ctx.shadowBlur = 10;
            ctx.shadowColor = this.color;
            ctx.fillStyle = this.color;
            ctx.fill();
            ctx.restore();
        }

        update() {
            this.x += this.velocity.x;
            this.y += this.velocity.y;
            this.alpha -= this.decay;
        }
    }

    let mouseOverCanvas = false;
    let mouseX = 0;
    let mouseY = 0;

    canvas.addEventListener('mousemove', (e) => {
        const rect = canvas.getBoundingClientRect();
        mouseX = e.offsetX;
        mouseY = e.offsetY;
    });

    canvas.addEventListener('mouseenter', () => {
        mouseOverCanvas = true;
    });

    canvas.addEventListener('mouseleave', () => {
        mouseOverCanvas = false;
    });

    function animateVideoSimulation() {
        requestAnimationFrame(animateVideoSimulation);
        
        const w = canvas.width / window.devicePixelRatio;
        const h = canvas.height / window.devicePixelRatio;
        
        // Dynamic clear colors based on theme (remembering: body.light-theme = dark gallery mode)
        const isDarkGallery = document.body.classList.contains('light-theme');
        ctx.fillStyle = isDarkGallery ? 'rgba(17, 17, 17, 0.15)' : 'rgba(246, 245, 240, 0.18)';
        ctx.fillRect(0, 0, w, h);

        // Alignment geometries styling
        ctx.strokeStyle = isDarkGallery ? 'rgba(246, 245, 240, 0.05)' : 'rgba(17, 17, 17, 0.05)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.arc(w/2, h/2, Math.min(w, h)*0.35, 0, Math.PI * 2);
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(w/2, h/2, Math.min(w, h)*0.2, 0, Math.PI * 2);
        ctx.stroke();

        // Crosshairs alignment
        ctx.beginPath();
        ctx.moveTo(w/2, 20);
        ctx.lineTo(w/2, h - 20);
        ctx.moveTo(20, h/2);
        ctx.lineTo(w - 20, h/2);
        ctx.stroke();

        // Draw elegant curve representing mudras
        angle += 0.02;
        const radiusMultiplier = Math.min(w, h) * 0.28;
        const targetX = w/2 + Math.sin(angle * 1.5) * Math.cos(angle) * radiusMultiplier;
        const targetY = h/2 + Math.cos(angle * 2.2) * radiusMultiplier;

        // Dust particle emitter
        if (particles.length < maxParticles) {
            const inkColor = isDarkGallery ? '#a77d5f' : '#111111';
            const roseColor = isDarkGallery ? '#ffffff' : '#a77d5f';
            particles.push(new Particle(
                targetX, 
                targetY, 
                Math.random() * 3 + 1, 
                Math.random() > 0.45 ? inkColor : roseColor,
                {
                    x: (Math.random() - 0.5) * 1.2,
                    y: (Math.random() - 0.5) * 1.2
                }
            ));
        }

        // Draw cursor geometric alignment matrix if hovered
        if (mouseOverCanvas) {
            ctx.strokeStyle = isDarkGallery ? 'rgba(246, 245, 240, 0.2)' : 'rgba(17, 17, 17, 0.12)';
            ctx.lineWidth = 1;
            
            // Core cursor tracker circle
            ctx.beginPath();
            ctx.arc(mouseX, mouseY, 30, 0, Math.PI * 2);
            ctx.stroke();
            
            // Golden alignment grid box
            ctx.strokeRect(mouseX - 35, mouseY - 35, 70, 70);
            
            // Golden crosshairs on cursor
            ctx.beginPath();
            ctx.moveTo(mouseX - 50, mouseY);
            ctx.lineTo(mouseX + 50, mouseY);
            ctx.moveTo(mouseX, mouseY - 50);
            ctx.lineTo(mouseX, mouseY + 50);
            ctx.stroke();
            
            // Connect line between cursor and target mudra emitter
            ctx.strokeStyle = isDarkGallery ? 'rgba(212, 175, 55, 0.25)' : 'rgba(184, 93, 108, 0.25)';
            ctx.setLineDash([4, 4]);
            ctx.beginPath();
            ctx.moveTo(mouseX, mouseY);
            ctx.lineTo(targetX, targetY);
            ctx.stroke();
            ctx.setLineDash([]);
            
            // Additional particles at cursor
            if (particles.length < maxParticles) {
                const cursorParticleColor = isDarkGallery ? '#a77d5f' : '#a77d5f';
                particles.push(new Particle(
                    mouseX,
                    mouseY,
                    Math.random() * 2 + 1,
                    cursorParticleColor,
                    {
                        x: (Math.random() - 0.5) * 1.5,
                        y: (Math.random() - 0.5) * 1.5
                    }
                ));
            }
        }

        // Render particles
        for (let i = particles.length - 1; i >= 0; i--) {
            particles[i].update();
            particles[i].draw();
            if (particles[i].alpha <= 0) {
                particles.splice(i, 1);
            }
        }

        // Draw dynamic hand pointer position
        const primaryGlow = isDarkGallery ? '#a77d5f' : '#111111';
        ctx.shadowBlur = 15;
        ctx.shadowColor = primaryGlow;
        ctx.fillStyle = primaryGlow;
        ctx.beginPath();
        ctx.arc(targetX, targetY, 6, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
    }

    animateVideoSimulation();
    }

    // Scroll Reveal Intersection Observer
    const reveals = document.querySelectorAll('.reveal');
    const revealObserver = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('active', 'in');
                revealObserver.unobserve(entry.target);
            }
        });
    }, {
        threshold: 0.12
    });
    reveals.forEach(el => revealObserver.observe(el));

    // Ken Burns background slideshow rotator for video-wrapper
    const slides = document.querySelectorAll('.video-slideshow .slide');
    if (slides.length > 0) {
        let currentSlide = 0;
        setInterval(() => {
            slides[currentSlide].classList.remove('active');
            currentSlide = (currentSlide + 1) % slides.length;
            slides[currentSlide].classList.add('active');
        }, 6000);
    }

    // YouTube Video Lightbox Overlay
    const lightboxModal = document.getElementById('lightbox-modal-backdrop');
    const lightboxClose = document.getElementById('lightbox-close-btn');
    const lightboxIframe = document.getElementById('lightbox-iframe');
    const socialLinks = document.querySelectorAll('.social-card-link');

    if (socialLinks && lightboxModal && lightboxIframe) {
        socialLinks.forEach(link => {
            link.addEventListener('click', (e) => {
                const videoUrl = link.getAttribute('data-video');
                if (videoUrl) {
                    e.preventDefault();
                    lightboxIframe.src = videoUrl;
                    lightboxModal.classList.add('active');
                }
            });
        });
    }

    function closeLightbox() {
        if (lightboxModal) lightboxModal.classList.remove('active');
        if (lightboxIframe) lightboxIframe.src = '';
    }

    if (lightboxClose) lightboxClose.addEventListener('click', closeLightbox);
    if (lightboxModal) {
        lightboxModal.addEventListener('click', (e) => {
            if (e.target === lightboxModal) closeLightbox();
        });
    }

    // Interactive Video Call Classroom Simulator
    const classroomModal = document.getElementById('classroom-modal-backdrop');
    const classroomClose = document.getElementById('classroom-close-btn');
    const btnEnterClassroom = document.getElementById('btn-enter-classroom');
    const btnLeaveClassroom = document.getElementById('btn-leave-classroom');
    
    const webcamVideo = document.getElementById('webcam-video');
    const webcamFallback = document.getElementById('webcam-fallback');
    const chatLog = document.getElementById('chat-messages-log');
    
    const btnToggleMic = document.getElementById('btn-toggle-mic');
    const btnToggleCam = document.getElementById('btn-toggle-cam');
    
    let localStream = null;
    let chatTimelineTimers = [];
    let micMuted = false;
    let camMuted = false;

    if (btnEnterClassroom && classroomModal) {
        btnEnterClassroom.addEventListener('click', () => {
            classroomModal.classList.add('active');
            startWebcamFeed();
            startGuruChatSimulation();
        });
    }

    function startWebcamFeed() {
        if (webcamVideo) webcamVideo.style.display = 'none';
        if (webcamFallback) webcamFallback.style.display = 'block';
        
        navigator.mediaDevices.getUserMedia({ video: true, audio: false })
            .then(stream => {
                localStream = stream;
                if (webcamVideo) {
                    webcamVideo.srcObject = stream;
                    webcamVideo.style.display = 'block';
                }
                if (webcamFallback) webcamFallback.style.display = 'none';
                camMuted = false;
                if (btnToggleCam) btnToggleCam.classList.remove('muted');
            })
            .catch(err => {
                console.warn("Webcam access failed or denied: ", err);
                if (webcamVideo) webcamVideo.style.display = 'none';
                if (webcamFallback) webcamFallback.style.display = 'block';
            });
    }

    function stopWebcamFeed() {
        if (localStream) {
            localStream.getTracks().forEach(track => track.stop());
            localStream = null;
        }
        if (webcamVideo) webcamVideo.srcObject = null;
    }

    function appendChatBubble(sender, message, type = 'guru') {
        if (!chatLog) return;
        const bubble = document.createElement('div');
        if (type === 'system') {
            bubble.className = 'chat-bubble system';
            bubble.innerHTML = `<span>${message}</span>`;
        } else {
            bubble.className = 'chat-bubble guru-msg';
            bubble.innerHTML = `
                <span class="chat-sender-name">${sender}</span>
                <p>${message}</p>
            `;
        }
        chatLog.appendChild(bubble);
        chatLog.scrollTop = chatLog.scrollHeight;
    }

    function startGuruChatSimulation() {
        if (!chatLog) return;
        // Clear previous logs
        chatLog.innerHTML = `
            <div class="chat-bubble system">
                <span>System: Connecting to Ms. Pallavi's private studio arena...</span>
            </div>
            <div class="chat-bubble system">
                <span>System: Secure 1-on-1 encryption authorized. Session started.</span>
            </div>
        `;
        
        // Timed feedback logs representing live AI/Guru adjustments
        const timer1 = setTimeout(() => {
            appendChatBubble('Ms. Pallavi', 'Namaste Sarah! 🙏 Welcome to your private demo class. Let\'s start by checking your posture. Please execute the basic Natyarambha stance.');
        }, 3000);
        
        const timer2 = setTimeout(() => {
            appendChatBubble('Ms. Pallavi', 'Very good, but look at your elbows. They are dropping down slightly. Keep your arms extended and parallel to the floor.');
        }, 9000);

        const timer3 = setTimeout(() => {
            appendChatBubble('Ms. Pallavi', 'Excellent adjustment! That is the perfect horizontal line. Now bend your knees slightly lower into the half-sitting Aramandi position.');
        }, 16000);

        chatTimelineTimers.push(timer1, timer2, timer3);
    }

    function clearChatTimers() {
        chatTimelineTimers.forEach(t => clearTimeout(t));
        chatTimelineTimers = [];
    }

    function leaveClassroom() {
        if (classroomModal) classroomModal.classList.remove('active');
        stopWebcamFeed();
        clearChatTimers();
    }

    // Toggle Mic
    if (btnToggleMic) {
        btnToggleMic.addEventListener('click', () => {
            micMuted = !micMuted;
            if (micMuted) {
                btnToggleMic.classList.add('muted');
                const icon = btnToggleMic.querySelector('i');
                if (icon) icon.className = 'fa-solid fa-microphone-slash';
                appendChatBubble('System', 'Your microphone has been muted.', 'system');
            } else {
                btnToggleMic.classList.remove('muted');
                const icon = btnToggleMic.querySelector('i');
                if (icon) icon.className = 'fa-solid fa-microphone';
                appendChatBubble('System', 'Your microphone is active.', 'system');
            }
        });
    }

    // Toggle Camera
    if (btnToggleCam) {
        btnToggleCam.addEventListener('click', () => {
            camMuted = !camMuted;
            if (camMuted) {
                btnToggleCam.classList.add('muted');
                const icon = btnToggleCam.querySelector('i');
                if (icon) icon.className = 'fa-solid fa-video-slash';
                if (webcamVideo) webcamVideo.style.display = 'none';
                if (webcamFallback) webcamFallback.style.display = 'block';
                if (localStream) {
                    localStream.getVideoTracks().forEach(track => track.enabled = false);
                }
                appendChatBubble('System', 'Your video feed is turned off.', 'system');
            } else {
                btnToggleCam.classList.remove('muted');
                const icon = btnToggleCam.querySelector('i');
                if (icon) icon.className = 'fa-solid fa-video';
                if (webcamVideo) webcamVideo.style.display = 'block';
                if (webcamFallback) webcamFallback.style.display = 'none';
                if (localStream) {
                    localStream.getVideoTracks().forEach(track => track.enabled = true);
                }
                appendChatBubble('System', 'Your video feed is active.', 'system');
            }
        });
    }

    if (classroomClose) classroomClose.addEventListener('click', leaveClassroom);
    if (btnLeaveClassroom) btnLeaveClassroom.addEventListener('click', leaveClassroom);
    if (classroomModal) {
        classroomModal.addEventListener('click', (e) => {
            if (e.target === classroomModal) leaveClassroom();
        });
    }

});
