// ── Global Scroll Position Restoration & Stability System ───────────────────
// Prevents the interface from snapping to the top on click, reload, navigation, or filter change.
(function () {
    const STORAGE_KEY_PREFIX = 'portal_scroll_y_';
    const SIDEBAR_SCROLL_KEY = 'portal_sidebar_scroll_top';

    // Disable browser default aggressive auto-scroll-to-top on navigation
    if ('scrollRestoration' in history) {
        history.scrollRestoration = 'manual';
    }

    function getScrollKey() {
        return STORAGE_KEY_PREFIX + window.location.pathname;
    }

    function getSidebarNav() {
        return document.querySelector('.portal-nav') || document.getElementById('appSidebar') || document.querySelector('.portal-sidebar');
    }

    function saveCurrentScroll() {
        try {
            const y = window.scrollY || window.pageYOffset || document.documentElement.scrollTop || 0;
            sessionStorage.setItem(getScrollKey(), String(y));
            sessionStorage.setItem('portal_last_pathname', window.location.pathname);
            saveSidebarScroll();
        } catch (e) { }
    }

    function saveSidebarScroll() {
        try {
            const nav = getSidebarNav();
            if (nav) {
                sessionStorage.setItem(SIDEBAR_SCROLL_KEY, String(nav.scrollTop));
            }
        } catch (e) { }
    }

    function restoreSavedScroll() {
        try {
            const lastPath = sessionStorage.getItem('portal_last_pathname');
            if (lastPath && lastPath === window.location.pathname && window.location.pathname !== '/') {
                const raw = sessionStorage.getItem(getScrollKey());
                if (raw !== null) {
                    const y = parseInt(raw, 10);
                    if (!isNaN(y) && y > 0) {
                        window.scrollTo({ top: y, behavior: 'instant' });
                    }
                }
            }
        } catch (e) { }
        restoreSidebarScroll();
    }

    function restoreSidebarScroll() {
        try {
            const nav = getSidebarNav();
            if (!nav) return;
            const rawSidebar = sessionStorage.getItem(SIDEBAR_SCROLL_KEY);
            if (rawSidebar !== null) {
                const top = parseInt(rawSidebar, 10);
                if (!isNaN(top) && top >= 0) {
                    nav.scrollTop = top;
                }
            }
        } catch (e) { }
    }

    // Save scroll on click of interactive elements
    document.addEventListener('click', (e) => {
        saveSidebarScroll();
        const interactive = e.target.closest('a, button, input[type="submit"], [data-domain-filter], .exact-kpi-card, .portal-slicer-btn, .portal-slicer-option, .portal-nav-link');
        if (interactive) {
            saveCurrentScroll();
            saveSidebarScroll();
            // Prevent empty or bare hash href from jumping viewport to top
            if (interactive.tagName === 'A') {
                const href = interactive.getAttribute('href');
                if (href === '#' || href === '' || href === 'javascript:void(0)' || (href && href.startsWith('javascript:'))) {
                    e.preventDefault();
                }
            }
        }
    }, { capture: true });

    // Save scroll on input/select change (e.g. filter dropdowns, slicers, workbook switch)
    document.addEventListener('change', (e) => {
        saveCurrentScroll();
        saveSidebarScroll();
    }, { capture: true });

    // Save scroll before any form submits (e.g. filters, reload, clear, upload)
    document.addEventListener('submit', () => {
        saveCurrentScroll();
        saveSidebarScroll();
    }, { capture: true });

    window.addEventListener('beforeunload', () => {
        saveCurrentScroll();
        saveSidebarScroll();
    });

    // Track main window scroll events
    let scrollTimeout = null;
    let hasUserInteracted = false;
    ['mousedown', 'keydown', 'wheel', 'touchstart'].forEach(evt => {
        window.addEventListener(evt, () => { hasUserInteracted = true; }, { passive: true, capture: true, once: true });
    });

    window.addEventListener('scroll', () => {
        if (!hasUserInteracted) return;
        if (scrollTimeout) clearTimeout(scrollTimeout);
        scrollTimeout = setTimeout(saveCurrentScroll, 100);
    }, { passive: true });

    // Track sidebar scroll events directly
    let sidebarScrollTimeout = null;
    function attachSidebarScrollTracker() {
        const nav = getSidebarNav();
        if (nav && !nav.__scrollAttached) {
            nav.__scrollAttached = true;
            nav.addEventListener('scroll', () => {
                if (sidebarScrollTimeout) clearTimeout(sidebarScrollTimeout);
                sidebarScrollTimeout = setTimeout(saveSidebarScroll, 80);
            }, { passive: true });
        }
    }

    // Restore scroll position persistently across DOM render stages
    function scheduleRestorations() {
        attachSidebarScrollTracker();
        restoreSavedScroll();
        requestAnimationFrame(restoreSavedScroll);
        [20, 50, 100, 200, 400, 800].forEach(ms => setTimeout(restoreSavedScroll, ms));
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', scheduleRestorations);
    } else {
        scheduleRestorations();
    }
    window.addEventListener('load', scheduleRestorations);

    // Expose helpers globally so other scripts can preserve sidebar scroll
    window.saveSidebarScroll = saveSidebarScroll;
    window.restoreSidebarScroll = restoreSidebarScroll;
})();

// ── Sidebar Collapse & Toggle System (Desktop & Mobile) ─────────────────────
(function () {
    // Restore collapsed preference immediately
    try {
        if (localStorage.getItem('portal_sidebar_collapsed') === '1' && window.innerWidth > 900) {
            document.body.classList.add('sidebar-collapsed');
        }
    } catch (e) { }

    function updateHamburgerTitles() {
        const sidebar = document.getElementById('appSidebar');
        const isMobile = window.innerWidth <= 900;
        const isExpanded = isMobile
            ? Boolean(sidebar?.classList.contains('is-open'))
            : !document.body.classList.contains('sidebar-collapsed');
        document.querySelectorAll('.exact-hamburger-btn').forEach(btn => {
            const action = isMobile
                ? (isExpanded ? 'Close navigation' : 'Open navigation')
                : (isExpanded ? 'Collapse sidebar' : 'Expand sidebar');
            btn.setAttribute('title', action + ' (Ctrl+B)');
            btn.setAttribute('aria-label', action);
            btn.setAttribute('aria-expanded', String(isExpanded));
            btn.classList.toggle('is-collapsed-state', !isExpanded);
        });
    }

    let _lastToggle = 0;
    function toggleSidebar() {
        const now = Date.now();
        if (now - _lastToggle < 200) return;
        _lastToggle = now;

        if (window.innerWidth <= 900) {
            const sidebar = document.getElementById('appSidebar');
            const backdrop = document.getElementById('sidebarBackdrop');
            const open = !sidebar?.classList.contains('is-open');
            sidebar?.classList.toggle('is-open', open);
            backdrop?.classList.toggle('is-open', open);
            if (backdrop) backdrop.hidden = !open;
        } else {
            document.body.classList.toggle('sidebar-collapsed');
            try {
                localStorage.setItem('portal_sidebar_collapsed', document.body.classList.contains('sidebar-collapsed') ? '1' : '0');
            } catch (e) { }
        }
        updateHamburgerTitles();
    }

    window.toggleSidebar = toggleSidebar;

    // Delegated click handler for hamburger and toggle buttons
    document.addEventListener('click', (e) => {
        const btn = e.target.closest('.exact-hamburger-btn, #sidebarToggle');
        if (btn) {
            e.preventDefault();
            e.stopPropagation();
            toggleSidebar();
        }
    });

    document.addEventListener('DOMContentLoaded', () => {
        updateHamburgerTitles();

        const selector = document.getElementById('globalWorkbookSelect');
        selector?.addEventListener('change', () => {
            const url = new URL(window.location.href);
            url.searchParams.set('wb', selector.value);
            window.location.assign(url.toString());
        });

        const backdrop = document.getElementById('sidebarBackdrop');
        backdrop?.addEventListener('click', () => {
            const sidebar = document.getElementById('appSidebar');
            sidebar?.classList.remove('is-open');
            backdrop.classList.remove('is-open');
            backdrop.hidden = true;
            updateHamburgerTitles();
        });

        // Keyboard shortcut Ctrl+B / Cmd+B to toggle sidebar
        document.addEventListener('keydown', (e) => {
            if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
                e.preventDefault();
                toggleSidebar();
            }
        });
    });
    window.addEventListener('resize', updateHamburgerTitles, { passive: true });
})();
