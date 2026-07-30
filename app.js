/* Interactive Prototype Logic - Dhwani Dance School */

document.addEventListener('DOMContentLoaded', () => {
    
    // Global User State
    const userState = {
        name: 'Sarah Jenkins',
        email: 'sarah.jenkins@gmail.com',
        timezone: '',
        selectedDate: '',
        selectedTime: '',
        selectedPlanName: '3-Day Pass',
        selectedPlanPrice: '$50.00',
        currentStep: 1
    };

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
            if (userState.selectedPlanName.includes('Local') || document.getElementById('pass-local').classList.contains('active')) {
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
        if (session) {
            if (loggedOutActions) loggedOutActions.classList.add('hidden');
            if (userProfileMenu) userProfileMenu.classList.remove('hidden');
            if (headerUsername) headerUsername.textContent = session.name.split(' ')[0] || session.name;
            
            // Populating student dashboard details
            if (dashUsername) dashUsername.textContent = session.name.split(' ')[0] || session.name;
            if (dashDay) dashDay.textContent = session.date.split(',').slice(0, 2).join(',');
            if (dashTime) dashTime.textContent = session.time;
            if (dashTz) dashTz.textContent = getTimeZoneAbbreviation(session.timezone);
            if (dashPlanName) dashPlanName.textContent = session.planName;
            if (dashPlanPrice) dashPlanPrice.textContent = session.planPrice;

            if (session.planName.includes('Certification')) {
                const dashStatus = document.getElementById('dash-status-text');
                if (dashStatus) dashStatus.textContent = 'Certification Pass Active';
                if (upgradePromoBox) upgradePromoBox.classList.add('hidden');
            } else {
                const dashStatus = document.getElementById('dash-status-text');
                if (dashStatus) dashStatus.textContent = '3-Day Pass Active';
                if (upgradePromoBox) upgradePromoBox.classList.remove('hidden');
            }

            if (memberDashboard) memberDashboard.classList.remove('hidden');
        } else {
            if (loggedOutActions) loggedOutActions.classList.remove('hidden');
            if (userProfileMenu) userProfileMenu.classList.add('hidden');
            if (memberDashboard) memberDashboard.classList.add('hidden');
        }
    }

    // Run UI layout check initially
    updateAuthUI(activeSession);

    // Profile Trigger Menu Toggle
    if (profileTriggerBtn && userProfileMenu) {
        profileTriggerBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            userProfileMenu.classList.toggle('open');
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
            localStorage.removeItem('userSession');
            activeSession = null;
            updateAuthUI(null);
            window.scrollTo({ top: 0, behavior: 'smooth' });
        });
    }


    /* --- LOGIN MODAL LOGIC --- */
    
    if (headerLoginTrigger && loginModalBackdrop) {
        headerLoginTrigger.addEventListener('click', () => {
            loginModalBackdrop.classList.add('active');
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

    if (loginForm && loginSpinner && loginModalBackdrop) {
        loginForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const enteredEmail = document.getElementById('login-email').value;
            
            loginSpinner.classList.remove('hidden');
            
            setTimeout(() => {
                loginSpinner.classList.add('hidden');
                loginModalBackdrop.classList.remove('active');
                
                // Generate standard session credentials
                const sessionData = {
                    name: enteredEmail.includes('jenkins') ? 'Sarah Jenkins' : 'Dance Scholar',
                    email: enteredEmail,
                    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York',
                    date: 'Tuesday, August 11, 2026',
                    time: '02:00 PM',
                    planName: '3-Day Pass',
                    planPrice: '$50.00'
                };
                
                localStorage.setItem('userSession', JSON.stringify(sessionData));
                activeSession = sessionData;
                updateAuthUI(sessionData);
                
                // Redirect smooth
                setTimeout(() => {
                    if (memberDashboard) {
                        memberDashboard.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    }
                }, 300);
                
            }, 1200);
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
        
        // Dynamic full-stack routing helper with fallback handlers
        function callAPI(endpoint, options = {}, mockFallback = null) {
            const isLocalhost = window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1';
            const apiBase = isLocalhost ? 'http://127.0.0.1:5000' : '';
            
            // In production (GitHub Pages) where there is no public backend configured,
            // fall back to mock client-side simulations instantly to prevent mixed content errors
            if (!isLocalhost && !apiBase) {
                console.log(`[GitHub Pages Sandbox] Graceful fallback active for ${endpoint}`);
                return Promise.resolve(mockFallback);
            }
            
            const url = apiBase ? `${apiBase}${endpoint}` : endpoint;
            
            return fetch(url, options)
                .then(res => {
                    if (!res.ok) {
                        if (res.status === 409) {
                            throw new Error('This slot is already booked. Please choose another slot.');
                        }
                        throw new Error(`API returned HTTP error ${res.status}`);
                    }
                    return res.json();
                })
                .catch(err => {
                    console.warn(`Connection failed for ${endpoint}:`, err);
                    if (mockFallback !== null) {
                        console.log(`[API connection down] Using local sandbox data for ${endpoint}`);
                        return Promise.resolve(mockFallback);
                    }
                    throw err;
                });
        }
        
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
            }, {
                status: 'success',
                user: {
                    email: 'sarah.jenkins@gmail.com',
                    name: 'Sarah Jenkins'
                }
            })
            .then(data => {
                if (authSpinner) authSpinner.classList.add('hidden');
                
                // Set authenticated details
                userState.name = data.user.name;
                userState.email = data.user.email;
                if (webhookEmailVal) webhookEmailVal.textContent = data.user.email;
                
                navigateToStep(2);
            })
            .catch(err => {
                if (authSpinner) authSpinner.classList.add('hidden');
                alert(err.message || 'Google Auth verification failed. Please try again.');
            });
        };

        function initGoogleSignIn() {
            if (window.google && googleSignInContainer) {
                callAPI('/api/config', {}, {
                    google_client_id: '820233499753-mfl4gn0adgsb0dpk7lr0m7n4mll7362t.apps.googleusercontent.com'
                })
                .then(config => {
                    const clientId = config.google_client_id;
                    google.accounts.id.initialize({
                        client_id: clientId,
                        callback: window.handleGoogleCredential
                    });
                    google.accounts.id.renderButton(
                        googleSignInContainer,
                        { theme: "filled_black", size: "large", shape: "pill", width: "240" }
                    );
                })
                .catch(() => {
                    console.error("Failed to load backend client config");
                    google.accounts.id.initialize({
                        client_id: "820233499753-mfl4gn0adgsb0dpk7lr0m7n4mll7362t.apps.googleusercontent.com",
                        callback: window.handleGoogleCredential
                    });
                    google.accounts.id.renderButton(
                        googleSignInContainer,
                        { theme: "filled_black", size: "large", shape: "pill", width: "240" }
                    );
                });
            }
        }
        
        // Load GIS Button
        setTimeout(initGoogleSignIn, 500);

        // Handle developer sandbox bypass
        const devSandboxLogin = document.getElementById('dev-sandbox-login');
        if (devSandboxLogin) {
            devSandboxLogin.addEventListener('click', () => {
                window.handleGoogleCredential({
                    credential: 'mock_jwt_token_bypass_auth'
                });
            });
        }

        // STEP 2: Timezone and dynamic scheduling slot database checking
        if (backToStep1) {
            backToStep1.addEventListener('click', () => navigateToStep(1));
        }

        function setupSmartScheduler() {
            const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'America/New_York';
            userState.timezone = tz;
            if (clientTimezoneText) clientTimezoneText.textContent = `${tz} (${getTimeZoneAbbreviation(tz)})`;

            if (daysWrapper) daysWrapper.innerHTML = '';
            if (slotsWrapper) slotsWrapper.innerHTML = '';
            if (confirmBookingBtn) confirmBookingBtn.disabled = true;
            
            // Generate next 3 days
            const days = [];
            const baseDate = new Date();
            for (let i = 1; i <= 3; i++) {
                const nextDay = new Date(baseDate);
                nextDay.setDate(baseDate.getDate() + i);
                days.push(nextDay);
            }

            days.forEach((day, index) => {
                const tab = document.createElement('button');
                tab.className = `day-tab ${index === 0 ? 'active' : ''}`;
                
                const options = { weekday: 'short', month: 'short', day: 'numeric' };
                tab.textContent = day.toLocaleDateString('en-US', options);
                tab.dataset.dateString = day.toDateString();
                
                tab.addEventListener('click', () => {
                    document.querySelectorAll('.day-tab').forEach(t => t.classList.remove('active'));
                    tab.classList.add('active');
                    fetchBookedSlotsAndRender(new Date(tab.dataset.dateString));
                });
                
                if (daysWrapper) daysWrapper.appendChild(tab);
            });

            fetchBookedSlotsAndRender(days[0]);
        }

        function fetchBookedSlotsAndRender(dateObj) {
            userState.selectedDate = dateObj.toDateString();
            if (slotsWrapper) {
                slotsWrapper.innerHTML = `<div style="grid-column: 1/-1; color: var(--jasmine-dim); font-size:0.9rem;"><i class="fa-solid fa-spinner fa-spin" style="margin-right:8px;"></i>Checking availability...</div>`;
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
            if (confirmBookingBtn) confirmBookingBtn.disabled = true;

            // Operational times mapping
            const baseISTTimes = [
                { hr: 10, min: 0, label: "10:00 AM IST" },
                { hr: 11, min: 30, label: "11:30 AM IST" },
                { hr: 14, min: 0, label: "02:00 PM IST" },
                { hr: 15, min: 30, label: "03:30 PM IST" },
                { hr: 17, min: 0, label: "05:00 PM IST" }
            ];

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

                const slotCard = document.createElement('div');
                slotCard.className = `slot-card ${isBooked ? 'disabled' : ''}`;
                
                if (isBooked) {
                    slotCard.style.cssText = 'opacity: 0.35; cursor: not-allowed; border-color: rgba(255,255,255,0.05);';
                    slotCard.innerHTML = `
                        <div style="font-weight:600; font-size:0.9rem; text-decoration: line-through; color: var(--jasmine-dim);">${localTimeString}</div>
                        <div style="font-size:0.7rem; color:var(--text-muted); margin-top:3px;">Booked</div>
                    `;
                } else {
                    slotCard.innerHTML = `
                        <div style="font-weight:600; font-size:0.9rem;">${localTimeString}</div>
                        <div style="font-size:0.7rem; color:var(--jasmine-faint); margin-top:3px;">${getTimeZoneAbbreviation(userState.timezone)}</div>
                    `;
                    slotCard.addEventListener('click', () => {
                        document.querySelectorAll('.slot-card').forEach(c => c.classList.remove('selected'));
                        slotCard.classList.add('selected');
                        userState.selectedTime = localTimeString;
                        userState.selectedIstTime = time.label;
                        if (confirmBookingBtn) confirmBookingBtn.disabled = false;
                    });
                }

                if (slotsWrapper) slotsWrapper.appendChild(slotCard);
            });
        }

        if (confirmBookingBtn) {
            confirmBookingBtn.addEventListener('click', () => {
                navigateToStep(3);
            });
        }

        // STEP 3: Secure Stripe Hosted Checkout Redirect
        priceOptions.forEach(card => {
            card.addEventListener('click', () => {
                priceOptions.forEach(opt => opt.classList.remove('active'));
                card.classList.add('active');
                
                const price = card.dataset.price;
                const name = card.dataset.name;
                
                if (price === '50') {
                    userState.selectedPlanName = name;
                    userState.selectedPlanPrice = '$50.00';
                    if (checkoutAmountDisplay) checkoutAmountDisplay.textContent = '$50.00';
                    if (submitPaymentBtn) submitPaymentBtn.innerHTML = '<i class="fa-solid fa-shield-halved"></i> Authorize & Secure Spot';
                } else if (price === '1599') {
                    userState.selectedPlanName = name;
                    userState.selectedPlanPrice = '$1,599.00';
                    if (checkoutAmountDisplay) checkoutAmountDisplay.textContent = '$1,599.00';
                    if (submitPaymentBtn) submitPaymentBtn.innerHTML = '<i class="fa-solid fa-shield-halved"></i> Set Up 0% EMI ($133.25/mo)';
                } else if (price === 'local') {
                    updateLocalSelection();
                }
            });
        });

        submitPaymentBtn.addEventListener('click', (e) => {
            e.preventDefault();
            const cardNameInput = document.getElementById('card-name');
            const cardName = cardNameInput ? cardNameInput.value : userState.name;
            userState.name = cardName;
            
            if (paymentSpinner) paymentSpinner.classList.remove('hidden');
            if (paymentLoadingText) paymentLoadingText.textContent = "Locking slot & generating Razorpay order...";
            
            callAPI('/api/create-razorpay-order', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    name: userState.name,
                    email: userState.email,
                    date: userState.selectedDate,
                    time: userState.selectedTime,
                    timezone: userState.timezone,
                    ist_time: userState.selectedIstTime,
                    plan_name: userState.selectedPlanName,
                    price: userState.selectedPlanPrice
                })
            }, {
                order_id: `order_mock_${Date.now()}`,
                amount: userState.selectedPlanPrice === '$50.00' ? 5000 : 159900,
                currency: 'USD',
                key: 'rzp_test_MockRazorpayKeyId12345'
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
                    description: `Enrollment: ${userState.selectedPlanName}`,
                    order_id: data.order_id,
                    handler: function(response) {
                        verifyRazorpayPayment(response);
                    },
                    prefill: {
                        name: userState.name,
                        email: userState.email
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
            }, {
                status: 'success',
                booking: {
                    name: userState.name,
                    email: userState.email,
                    timezone: userState.timezone,
                    date: userState.selectedDate,
                    time: userState.selectedTime,
                    plan_name: userState.selectedPlanName,
                    price: userState.selectedPlanPrice
                }
            })
            .then(data => {
                if (paymentSpinner) paymentSpinner.classList.add('hidden');
                navigateToStep(4);
                
                // Update final session states
                userState.name = data.booking.name;
                userState.email = data.booking.email;
                userState.timezone = data.booking.timezone;
                userState.selectedDate = data.booking.date;
                userState.selectedTime = data.booking.time;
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
                timezone: userState.timezone,
                date: userState.selectedDate,
                time: userState.selectedTime,
                planName: userState.selectedPlanName,
                planPrice: userState.selectedPlanPrice
            };

            localStorage.setItem('userSession', JSON.stringify(newSession));
            activeSession = newSession;
            updateAuthUI(newSession);

            if (window.location.pathname.includes('register.html')) {
                window.location.href = 'index.html#member-dashboard';
            } else {
                if (memberDashboard) {
                    memberDashboard.scrollIntoView({ behavior: 'smooth', block: 'start' });
                }
            }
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
    const ctx = canvas.getContext('2d');
    const soundBtn = document.getElementById('sound-btn');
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
    let currentSlide = 0;
    setInterval(() => {
        slides[currentSlide].classList.remove('active');
        currentSlide = (currentSlide + 1) % slides.length;
        slides[currentSlide].classList.add('active');
    }, 6000);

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
