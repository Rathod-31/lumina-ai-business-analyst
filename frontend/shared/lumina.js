/* ============================================================================
   LUMINA AI — SHARED CLIENT UTILITIES v1.0
   Location: frontend/shared/lumina.js
   Pure Vanilla JS — No external frameworks required
   ============================================================================ */

(function (global) {
  'use strict';

  const API_BASE = (() => {
    if (typeof window === 'undefined' || !window.location) {
      return 'http://127.0.0.1:8000';
    }
    const { protocol, hostname, port } = window.location;
    if (!port || port === '80' || port === '443') {
      return `${protocol}//${hostname}`;
    }
    return `${protocol}//${hostname}:${port}`;
  })();
  const TOKEN_KEY = 'lumina_token';
  const SESSIONS_KEY = 'lumina_chat_sessions';

  // ── 1. AUTH UTILITIES ───────────────────────────────────────────────────
  function getToken() {
    try {
      return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY) || null;
    } catch (e) {
      return null;
    }
  }

  function setToken(token) {
    try {
      localStorage.setItem(TOKEN_KEY, token);
      sessionStorage.setItem(TOKEN_KEY, token);
    } catch (e) { }
  }

  function clearToken() {
    try {
      localStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(TOKEN_KEY);
    } catch (e) { }
  }

  async function autoLogin() {
    try {
      const res = await fetch(API_BASE + '/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: 'guest', password: 'guest' })
      });
      const data = await res.json();
      if (data && data.access_token) {
        setToken(data.access_token);
        return data.access_token;
      }
    } catch (e) {
      console.warn('[Lumina] Auto-login failed:', e);
    }
    return null;
  }

  function isAuthenticated() {
    return !!getToken();
  }

  function requireAuth() {
    if (!isAuthenticated()) {
      const page = window.location.pathname.split('/').pop() || 'home.html';
      if (page !== 'auth.html' && page !== 'landing.html') {
        window.location.href = `/pages/auth.html?redirect=${encodeURIComponent(page)}`;
        return false;
      }
    }
    return true;
  }

  function getAuthHeaders(extraHeaders) {
    const headers = { 'Content-Type': 'application/json' };
    const token = getToken();
    if (token) {
      headers['Authorization'] = 'Bearer ' + token;
    }
    return Object.assign(headers, extraHeaders || {});
  }

  async function handleAuthError(res) {
    if (res.status === 401) {
      clearToken();
      const newToken = await autoLogin();
      return !!newToken;
    }
    return false;
  }

  // ── 2. API CLIENT WRAPPERS ──────────────────────────────────────────────
  async function apiGet(endpoint) {
    if (!getToken()) await autoLogin();
    let res = await fetch(API_BASE + endpoint, {
      method: 'GET',
      headers: getAuthHeaders()
    });
    if (res.status === 401) {
      clearToken();
      await autoLogin();
      res = await fetch(API_BASE + endpoint, { method: 'GET', headers: getAuthHeaders() });
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    return res.json();
  }

  async function apiPost(endpoint, body) {
    if (!getToken()) await autoLogin();
    let res = await fetch(API_BASE + endpoint, {
      method: 'POST',
      headers: getAuthHeaders(),
      body: JSON.stringify(body || {})
    });
    if (res.status === 401) {
      clearToken();
      await autoLogin();
      res = await fetch(API_BASE + endpoint, {
        method: 'POST',
        headers: getAuthHeaders(),
        body: JSON.stringify(body || {})
      });
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    return res.json();
  }

  async function apiDelete(endpoint) {
    if (!getToken()) await autoLogin();
    let res = await fetch(API_BASE + endpoint, {
      method: 'DELETE',
      headers: getAuthHeaders()
    });
    if (res.status === 401) {
      clearToken();
      await autoLogin();
      res = await fetch(API_BASE + endpoint, { method: 'DELETE', headers: getAuthHeaders() });
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    return res.json().catch(() => ({}));
  }

  async function apiPostFormData(endpoint, formData) {
    const res = await fetch(API_BASE + endpoint, {
      method: 'POST',
      headers: (function () {
        const headers = {};
        const token = getToken();
        if (token) headers['Authorization'] = 'Bearer ' + token;
        return headers;
      })(),
      body: formData
    });
    if (handleAuthError(res)) return null;
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || err.error || err.message || `Upload failed with status ${res.status}`);
    }
    return res.json();
  }

  // ── 3. SSE STREAMING HANDLER ─────────────────────────────────────────────
  function streamSSE(endpoint, params, callbacks) {
    const cb = callbacks || {};
    const url = new URL(API_BASE + endpoint);
    Object.keys(params || {}).forEach(k => {
      if (params[k] !== undefined && params[k] !== null) {
        url.searchParams.set(k, params[k]);
      }
    });
    const token = getToken();
    if (token) {
      url.searchParams.set('token', token);
    }

    let es;
    try {
      es = new EventSource(url.toString());
    } catch (e) {
      cb.onError && cb.onError(e);
      return null;
    }

    es.onopen = () => cb.onStart && cb.onStart();
    es.onmessage = (ev) => {
      try {
        const d = JSON.parse(ev.data);
        if (d.done) {
          cb.onDone && cb.onDone(d);
          es.close();
        } else if (d.token) {
          cb.onToken && cb.onToken(d.token, d);
        }
      } catch (e) {
        if (ev.data) cb.onToken && cb.onToken(ev.data, {});
      }
    };
    es.onerror = (e) => {
      cb.onError && cb.onError(e);
      es.close();
    };

    return es;
  }

  // ── 4. TOAST NOTIFICATIONS ──────────────────────────────────────────────
  function ensureToastHost() {
    let host = document.getElementById('toast-host');
    if (!host) {
      host = document.createElement('div');
      host.id = 'toast-host';
      host.className = 'toast-host';
      document.body.appendChild(host);
    }
    return host;
  }

  function showToast(message, type, duration) {
    const host = ensureToastHost();
    const toast = document.createElement('div');
    toast.className = `toast ${type || 'info'}`;
    toast.innerHTML = `<span>${escapeHtml(message)}</span>`;
    host.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateX(20px)';
      setTimeout(() => toast.remove(), 250);
    }, duration || 3500);
  }

  function showSuccess(msg) { showToast(msg, 'success'); }
  function showError(msg) { showToast(msg, 'error'); }
  function showWarning(msg) { showToast(msg, 'warning'); }
  function showInfo(msg) { showToast(msg, 'info'); }

  // ── 5. FORMATTING HELPERS ──────────────────────────────────────────────
  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }

  function formatCurrency(val) {
    if (val === null || val === undefined || isNaN(val)) return '—';
    const num = Number(val);
    const abs = Math.abs(num);
    if (abs >= 1e9) return '$' + (num / 1e9).toFixed(2) + 'B';
    if (abs >= 1e6) return '$' + (num / 1e6).toFixed(2) + 'M';
    if (abs >= 1e3) return '$' + (num / 1e3).toFixed(1) + 'K';
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(num);
  }

  function formatNumber(val, decimals) {
    if (val === null || val === undefined || isNaN(val)) return '—';
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: decimals ?? 0 }).format(val);
  }

  function formatPercent(val) {
    if (val === null || val === undefined || isNaN(val)) return '—';
    return (Number(val) * 100).toFixed(1) + '%';
  }

  function timeAgo(isoDate) {
    if (!isoDate) return '—';
    const d = new Date(isoDate).getTime();
    if (isNaN(d)) return '—';
    const diff = Math.floor((Date.now() - d) / 1000);
    if (diff < 10) return 'just now';
    if (diff < 60) return diff + 's ago';
    if (diff < 3600) return Math.floor(diff / 60) + 'm ago';
    if (diff < 86400) return Math.floor(diff / 3600) + 'h ago';
    return Math.floor(diff / 86400) + 'd ago';
  }

  // ── 6. INLINE MARKDOWN RENDERER ─────────────────────────────────────────
  function renderMarkdown(md) {
    if (!md) return '';
    let html = escapeHtml(md);

    // Code blocks
    html = html.replace(/```([\s\S]*?)```/g, '<pre><code>$1</code></pre>');
    // Inline code
    html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
    // Bold
    html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    // Italic
    html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    // Headings
    html = html.replace(/^### (.*$)/gim, '<h3>$1</h3>');
    html = html.replace(/^## (.*$)/gim, '<h2>$1</h2>');
    html = html.replace(/^# (.*$)/gim, '<h1>$1</h1>');
    // Unordered lists
    html = html.replace(/^\- (.*$)/gim, '<li>$1</li>');
    html = html.replace(/(<li>.*<\/li>)/sim, '<ul>$1</ul>');
    // Line breaks
    html = html.replace(/\n/g, '<br>');

    return html;
  }

  // ── 7. NAVIGATION HELPER ────────────────────────────────────────────────
  function goTo(pageName) {
    window.location.href = `/pages/${pageName}`;
  }

  function toast(message, type = 'info', duration = 3500) {
    showToast(message, type, duration);
  }

  function formatSize(bytes) {
    if (!bytes || isNaN(bytes)) return '0 B';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    return (bytes / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
  }

  function formatDate(isoDate) {
    if (!isoDate) return 'Unknown';
    const d = new Date(isoDate);
    const now = new Date();
    const diffMs = now - d;
    const diffMins = Math.floor(diffMs / 60000);
    const diffHours = Math.floor(diffMins / 60);
    const diffDays = Math.floor(diffHours / 24);
    if (diffMins < 1) return 'Just now';
    if (diffMins < 60) return diffMins + 'm ago';
    if (diffHours < 24) return diffHours + 'h ago';
    if (diffDays < 7) return diffDays + 'd ago';
    return d.toLocaleDateString();
  }

  function getFileIcon(filename) {
    if (!filename) return '📄';
    const ext = filename.split('.').pop().toLowerCase();
    const icons = {
      'pdf': '📄', 'txt': '📝', 'csv': '📊',
      'md': '📋', 'docx': '📃', 'json': '⚙️',
      'html': '🌐', 'xml': '📰'
    };
    return icons[ext] || '📄';
  }

  // Export to global object
  global.Lumina = {
    API_BASE,
    getToken,
    setToken,
    clearToken,
    isAuthenticated,
    requireAuth,
    getAuthHeaders,
    apiGet,
    apiPost,
    apiPostFormData,
    apiDelete,
    streamSSE,
    toast,
    showToast,
    showSuccess,
    showError,
    showWarning,
    showInfo,
    formatSize,
    formatDate,
    getFileIcon,
    escapeHtml,
    formatCurrency,
    formatNumber,
    formatPercent,
    timeAgo,
    renderMarkdown,
    goTo
  };

})(window);
