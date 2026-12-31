/* DonationDesk — interface interactions and motion */
(function () {
  'use strict';

  var doc = document;
  var root = doc.documentElement;
  root.classList.add('js-ready');

  function $(selector, scope) {
    return (scope || doc).querySelector(selector);
  }
  function $$(selector, scope) {
    return Array.prototype.slice.call((scope || doc).querySelectorAll(selector));
  }

  var reduceMotion = false;
  try {
    reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch (err) { /* older browsers */ }

  /* ---------------------------------------------------------- top progress */
  var progress = $('#topProgress');
  var progressTimer = null;

  function showProgress() {
    if (!progress) return;
    window.clearTimeout(progressTimer);
    progress.classList.remove('done');
    // Force a reflow so the bar restarts from zero on quick clicks.
    void progress.offsetWidth;
    progress.classList.add('active');
  }
  function finishProgress() {
    if (!progress) return;
    progress.classList.remove('active');
    progress.classList.add('done');
    progressTimer = window.setTimeout(function () {
      progress.classList.remove('done');
    }, 600);
  }

  doc.addEventListener('click', function (event) {
    var link = event.target.closest ? event.target.closest('a[href]') : null;
    if (!link) return;
    if (link.target === '_blank' || link.hasAttribute('download')) return;
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
    var href = link.getAttribute('href') || '';
    if (!href || href.charAt(0) === '#' || href.indexOf('javascript:') === 0) return;
    var url;
    try { url = new URL(link.href, window.location.href); } catch (err) { return; }
    if (url.origin !== window.location.origin) return;
    if (url.pathname === window.location.pathname && url.search === window.location.search && url.hash) return;
    showProgress();
  });
  doc.addEventListener('submit', function (event) {
    if (!event.defaultPrevented) showProgress();
  });
  window.addEventListener('pageshow', finishProgress);

  /* ------------------------------------------------------ sidebar collapsers */
  $$('[data-nav-toggle]').forEach(function (button) {
    var target = doc.getElementById(button.getAttribute('aria-controls'));
    if (!target) return;
    var storageKey = 'dd-nav-' + target.id;

    function setState(open, persist) {
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
      target.classList.toggle('collapsed', !open);
      if (persist) {
        try { window.localStorage.setItem(storageKey, open ? '1' : '0'); } catch (err) { /* private mode */ }
      }
    }

    var saved = null;
    try { saved = window.localStorage.getItem(storageKey); } catch (err) { saved = null; }
    var hasActive = !!target.querySelector('.nav-link.active');
    // Open by default. Keep the group open when it contains the page you are on.
    setState(saved === null || saved === '1' || hasActive, false);

    button.addEventListener('click', function () {
      setState(button.getAttribute('aria-expanded') !== 'true', true);
    });
  });

  /* ------------------------------------------------------- mobile navigation */
  var sidebar = $('#sidebar');
  var sidebarBackdrop = $('#sidebarBackdrop');
  var mobileMenuBtn = $('#mobileMenuBtn');
  var sidebarCloseTimer = null;

  function isMobile() {
    return window.matchMedia('(max-width: 920px)').matches;
  }
  function openSidebar() {
    if (!sidebar) return;
    window.clearTimeout(sidebarCloseTimer);
    sidebar.classList.add('open');
    if (sidebarBackdrop) {
      sidebarBackdrop.hidden = false;
      window.requestAnimationFrame(function () { sidebarBackdrop.classList.add('show'); });
    }
    if (mobileMenuBtn) mobileMenuBtn.setAttribute('aria-expanded', 'true');
    doc.body.classList.add('sidebar-open');
  }
  function closeSidebar() {
    if (!sidebar) return;
    sidebar.classList.remove('open');
    if (mobileMenuBtn) mobileMenuBtn.setAttribute('aria-expanded', 'false');
    doc.body.classList.remove('sidebar-open');
    if (sidebarBackdrop) {
      sidebarBackdrop.classList.remove('show');
      window.clearTimeout(sidebarCloseTimer);
      sidebarCloseTimer = window.setTimeout(function () {
        sidebarBackdrop.hidden = true;
      }, reduceMotion ? 0 : 280);
    }
  }
  if (mobileMenuBtn) {
    mobileMenuBtn.addEventListener('click', function () {
      if (sidebar && sidebar.classList.contains('open')) closeSidebar();
      else openSidebar();
    });
  }
  if (sidebarBackdrop) sidebarBackdrop.addEventListener('click', closeSidebar);
  $$('#sidebar a.nav-link, #sidebar .sidebar-link, #sidebar .brand').forEach(function (link) {
    link.addEventListener('click', function () {
      if (isMobile()) closeSidebar();
    });
  });
  window.addEventListener('resize', function () {
    if (!isMobile() && sidebar && sidebar.classList.contains('open')) closeSidebar();
  });

  /* ------------------------------------------------------------ account drawer */
  var drawer = $('#accountDrawer');
  var drawerOverlay = $('#accountOverlay');
  var drawerCloseTimer = null;
  var lastFocused = null;

  function drawerIsOpen() {
    return !!(drawer && !drawer.hidden && drawer.classList.contains('open'));
  }
  function openDrawer() {
    if (!drawer) return;
    window.clearTimeout(drawerCloseTimer);
    lastFocused = doc.activeElement;
    drawer.hidden = false;
    if (drawerOverlay) drawerOverlay.hidden = false;
    // Two frames give the browser time to paint the hidden state before animating in.
    window.requestAnimationFrame(function () {
      window.requestAnimationFrame(function () {
        drawer.classList.add('open');
        if (drawerOverlay) drawerOverlay.classList.add('open');
        drawer.setAttribute('aria-hidden', 'false');
      });
    });
    doc.body.classList.add('drawer-open');
    window.setTimeout(function () {
      var closeButton = drawer.querySelector('[data-account-close]');
      if (closeButton) closeButton.focus({ preventScroll: true });
    }, 80);
  }
  function closeDrawer() {
    if (!drawer || drawer.hidden) return;
    drawer.classList.remove('open');
    if (drawerOverlay) drawerOverlay.classList.remove('open');
    drawer.setAttribute('aria-hidden', 'true');
    doc.body.classList.remove('drawer-open');
    window.clearTimeout(drawerCloseTimer);
    drawerCloseTimer = window.setTimeout(function () {
      drawer.hidden = true;
      if (drawerOverlay) drawerOverlay.hidden = true;
    }, reduceMotion ? 0 : 400);
    if (lastFocused && typeof lastFocused.focus === 'function') {
      lastFocused.focus({ preventScroll: true });
    }
  }
  $$('[data-account-open]').forEach(function (button) {
    button.addEventListener('click', openDrawer);
  });
  $$('[data-account-close]').forEach(function (button) {
    button.addEventListener('click', closeDrawer);
  });
  if (drawerOverlay) drawerOverlay.addEventListener('click', closeDrawer);
  if (drawer) {
    drawer.addEventListener('keydown', function (event) {
      if (event.key !== 'Tab') return;
      var focusable = $$('a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])', drawer)
        .filter(function (el) { return el.offsetParent !== null; });
      if (!focusable.length) return;
      var first = focusable[0];
      var last = focusable[focusable.length - 1];
      if (event.shiftKey && doc.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && doc.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    });
  }

  /* ---------------------------------------------------------------- keyboard */
  doc.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      if (drawerIsOpen()) { closeDrawer(); return; }
      if (sidebar && sidebar.classList.contains('open')) { closeSidebar(); return; }
    }
    if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return;
    var target = event.target;
    var tag = target && target.tagName ? target.tagName.toLowerCase() : '';
    if (tag === 'input' || tag === 'textarea' || tag === 'select' || (target && target.isContentEditable)) return;
    if (drawerIsOpen()) return;
    var search = $('#globalSearch');
    if (!search) return;
    event.preventDefault();
    search.focus();
    if (typeof search.select === 'function') search.select();
  });

  /* ------------------------------------------------------------------- flashes */
  function dismissFlash(element) {
    if (!element || element.classList.contains('flash-out')) return;
    element.classList.add('flash-out');
    window.setTimeout(function () {
      if (element.parentNode) element.parentNode.removeChild(element);
    }, reduceMotion ? 0 : 320);
  }
  $$('[data-flash]').forEach(function (flash) {
    var close = flash.querySelector('[data-dismiss-flash]');
    if (close) close.addEventListener('click', function () { dismissFlash(flash); });
    if (flash.classList.contains('flash-success') || flash.classList.contains('flash-info')) {
      window.setTimeout(function () {
        if (doc.body.contains(flash)) dismissFlash(flash);
      }, 6500);
    }
  });

  /* -------------------------------------------------------------------- ripple */
  if (!reduceMotion) {
    $$('.btn, .nav-link, .drawer-link, .topbar-profile, .topbar-new, .shortcut-link, .hero-cta, .site-header-cta').forEach(function (el) {
      el.addEventListener('click', function (event) {
        if (event.detail === 0) return; // keyboard activation
        var rect = el.getBoundingClientRect();
        var size = Math.max(rect.width, rect.height) * 1.7;
        var ripple = doc.createElement('span');
        ripple.className = 'ripple';
        ripple.style.width = size + 'px';
        ripple.style.height = size + 'px';
        ripple.style.left = (event.clientX - rect.left - size / 2) + 'px';
        ripple.style.top = (event.clientY - rect.top - size / 2) + 'px';
        el.appendChild(ripple);
        window.setTimeout(function () {
          if (ripple.parentNode) ripple.parentNode.removeChild(ripple);
        }, 650);
      });
    });
  }

  /* ------------------------------------------------------------- number count-up */
  var numberFormatter = function (decimals) {
    try {
      return new Intl.NumberFormat('en-IN', {
        minimumFractionDigits: decimals,
        maximumFractionDigits: decimals
      });
    } catch (err) {
      return { format: function (value) { return value.toFixed(decimals); } };
    }
  };
  $$('[data-count-to]').forEach(function (el) {
    var target = parseFloat(el.getAttribute('data-count-to'));
    if (!isFinite(target)) return;
    var prefix = el.getAttribute('data-count-prefix') || '';
    var suffix = el.getAttribute('data-count-suffix') || '';
    var decimals = parseInt(el.getAttribute('data-count-decimals') || '0', 10);
    if (isNaN(decimals) || decimals < 0) decimals = 0;
    var formatter = numberFormatter(decimals);
    if (target === 0) {
      el.textContent = prefix + formatter.format(0) + suffix;
      return;
    }
    if (reduceMotion) {
      el.textContent = prefix + formatter.format(target) + suffix;
      return;
    }
    var startedAt = null;
    var duration = 950;
    function tick(now) {
      if (startedAt === null) startedAt = now;
      var progressValue = Math.min((now - startedAt) / duration, 1);
      var eased = 1 - Math.pow(1 - progressValue, 3);
      el.textContent = prefix + formatter.format(target * eased) + suffix;
      if (progressValue < 1) window.requestAnimationFrame(tick);
    }
    window.requestAnimationFrame(tick);
  });

  /* ------------------------------------------------------------ image previews */
  $$('input[type="file"][data-preview]').forEach(function (input) {
    input.addEventListener('change', function () {
      var file = input.files && input.files[0];
      var preview = $(input.getAttribute('data-preview'));
      if (!file || !preview) return;
      if (file.type && file.type.indexOf('image/') !== 0) return;
      var fallbackSelector = input.getAttribute('data-preview-fallback');
      var fallback = fallbackSelector ? $(fallbackSelector) : null;
      var reader = new FileReader();
      reader.onload = function (event) {
        preview.src = event.target.result;
        preview.hidden = false;
        if (fallback && fallback !== preview) fallback.hidden = true;
      };
      reader.readAsDataURL(file);
    });
  });

  /* ----------------------------------------------------------- password fields */
  $$('[data-toggle-password]').forEach(function (button) {
    var input = $(button.getAttribute('data-toggle-password'));
    if (!input) return;
    button.addEventListener('click', function () {
      var showing = input.type === 'text';
      input.type = showing ? 'password' : 'text';
      var label = showing ? 'Show' : 'Hide';
      var textTarget = button.querySelector('[data-toggle-text]');
      if (textTarget) textTarget.textContent = label;
      else button.textContent = label;
      button.classList.toggle('is-visible', !showing);
      button.setAttribute('aria-pressed', showing ? 'false' : 'true');
      if (button.hasAttribute('data-toggle-label')) {
        button.setAttribute('aria-label', showing ? 'Show password' : 'Hide password');
      }
      input.focus({ preventScroll: true });
    });
  });

  $$('[data-password-meter]').forEach(function (meter) {
    var input = $(meter.getAttribute('data-password-meter'));
    if (!input) return;
    var bars = $$('span', meter);
    function strength(value) {
      if (!value) return 0;
      var score = 0;
      if (value.length >= 8) score += 1;
      if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
      if (/\d/.test(value)) score += 1;
      if (/[^A-Za-z0-9]/.test(value)) score += 1;
      if (value.length >= 12 && score >= 3) score = 4;
      return Math.min(score, 4);
    }
    input.addEventListener('input', function () {
      var score = strength(input.value);
      meter.setAttribute('data-score', String(score));
      bars.forEach(function (bar, index) {
        bar.classList.toggle('on', input.value.length > 0 && index < score);
      });
    });
  });

  /* --------------------------------------------------------------- form loading */
  $$('form[data-loading]').forEach(function (form) {
    form.addEventListener('submit', function (event) {
      if (event.defaultPrevented) return;
      var button = form.querySelector('button[type="submit"]');
      if (!button || button.disabled) return;
      button.classList.add('is-loading');
      button.disabled = true;
      button.setAttribute('aria-busy', 'true');
      window.setTimeout(function () {
        if (!doc.body.contains(button)) return;
        button.classList.remove('is-loading');
        button.disabled = false;
        button.removeAttribute('aria-busy');
      }, 15000);
    });
  });

  /* ------------------------------------------------------------- header scroll */
  var siteHeader = $('#siteHeader');
  if (siteHeader) {
    var onHeaderScroll = function () {
      siteHeader.classList.toggle('scrolled', window.scrollY > 12);
    };
    onHeaderScroll();
    window.addEventListener('scroll', onHeaderScroll, { passive: true });
  }

  /* ------------------------------------------------------------ scroll reveal */
  var revealItems = $$('[data-reveal]');
  if (revealItems.length) {
    if (reduceMotion || !('IntersectionObserver' in window)) {
      revealItems.forEach(function (el) { el.classList.add('is-visible'); });
    } else {
      var revealObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-visible');
            revealObserver.unobserve(entry.target);
          }
        });
      }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
      revealItems.forEach(function (el) { revealObserver.observe(el); });
    }
  }

  /* ------------------------------------------------------------------ live clock */
  var clock = $('#liveClock');
  if (clock) {
    var updateClock = function () {
      var now = new Date();
      var datePart;
      var timePart;
      try {
        datePart = now.toLocaleDateString('en-IN', { weekday: 'short', day: '2-digit', month: 'short' });
        timePart = now.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true });
      } catch (err) {
        datePart = now.toDateString();
        timePart = now.toLocaleTimeString();
      }
      clock.textContent = datePart + ' · ' + timePart;
    };
    updateClock();
    window.setInterval(updateClock, 30000);
  }
})();
