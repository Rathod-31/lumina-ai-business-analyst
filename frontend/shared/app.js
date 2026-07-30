/* ============================================================================
   LUMINA AI — SHARED APP TOOLKIT v2.0
   Session 3 · Full SaaS-Grade Interactive Kit
   Location: frontend/shared/app.js
   ============================================================================
   
   USAGE (in every page):
     <script src="../shared/app.js" defer></script>
   
   AUTO-INIT:
     On DOMContentLoaded:
       - if body[data-require-auth="true"]: calls requireAuth()
       - if #sidebar-mount present: calls buildSidebar(body[data-page])
       - if #topbar-mount present: calls buildTopbar(...)
       - initializes cmd palette (Ctrl+K)
       - starts timestamp auto-refresh
   
   ============================================================================ */

(function(global){
  'use strict';

  // ==========================================================================
  // 1. CONFIGURATION
  // ==========================================================================
const API_BASE = (typeof window !== 'undefined' && window.location.origin)
    ? window.location.origin
    : 'http://localhost';
  const TOKEN_KEY = 'lumina_token';
  const SESSION_KEY = 'lumina_session_id';
  const HISTORY_KEY = 'lumina_history';
  const HISTORY_MAX = 200;
  const AUTH_PAGE = 'auth.html';

  // Lumina chart palette
  const CHART_PALETTE = ['#E85A4F', '#8AB4D6', '#6FB8B2', '#E5B15C', '#A099D9', '#7FB08A'];
  const CHART_PALETTE_DIM = [
    'rgba(232,90,79,0.15)', 'rgba(138,180,214,0.15)', 'rgba(111,184,178,0.15)',
    'rgba(229,177,92,0.15)', 'rgba(160,153,217,0.15)', 'rgba(127,176,138,0.15)'
  ];

  // ==========================================================================
  // 2. TOKEN & AUTH
  // ==========================================================================
  function getToken() {
    try { return localStorage.getItem(TOKEN_KEY) || sessionStorage.getItem(TOKEN_KEY) || null; } catch(e) { return null; }
  }
  function setToken(t) {
    try {
      localStorage.setItem(TOKEN_KEY, t);
      sessionStorage.setItem(TOKEN_KEY, t);
    } catch(e) {}
  }
  function clearToken() {
    try {
      localStorage.removeItem(TOKEN_KEY);
      sessionStorage.removeItem(TOKEN_KEY);
    } catch(e) {}
  }
  async function autoLoginApp() {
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
    } catch(e) {
      console.warn('[App] Auto-login failed:', e);
    }
    return null;
  }

  if (!getToken()) {
    autoLoginApp();
  }
  function isAuthenticated() { return !!getToken(); }

  function getUsernameFromToken() {
    const t = getToken();
    if (!t) return null;
    try {
      const p = JSON.parse(atob(t.split('.')[1]));
      return p.sub || null;
    } catch(e) { return null; }
  }

  function requireAuth() {
    if (!isAuthenticated()) {
      autoLoginApp().then(t => {
        if (!t) console.warn('[App] Guest login unresolved');
      });
    }
    return true;
  }

  function logout() {
    clearToken();
    try { sessionStorage.removeItem(SESSION_KEY); } catch(e) {}
    window.location.replace(AUTH_PAGE);
  }

  // ==========================================================================
  // 3. SESSION
  // ==========================================================================
  function generateSessionId() {
    return 'sess_' + Date.now().toString(36) + '_' + Math.random().toString(36).slice(2, 8);
  }
  function getOrCreateSessionId() {
    let sid = sessionStorage.getItem(SESSION_KEY);
    if (!sid) { sid = generateSessionId(); sessionStorage.setItem(SESSION_KEY, sid); }
    return sid;
  }
  function newSessionId() {
    const sid = generateSessionId();
    sessionStorage.setItem(SESSION_KEY, sid);
    return sid;
  }

  // ==========================================================================
  // 4. API HELPERS
  async function _handle(res) {
    if (res.status === 401) {
      clearToken();
      await autoLoginApp();
      return null;
    }
    if (!res.ok) {
      let msg = res.statusText;
      let errObj = null;
      try {
        errObj = await res.json();
        if (Array.isArray(errObj.detail)) {
          msg = errObj.detail.map(d => {
            const loc = Array.isArray(d.loc) ? d.loc.join('.') : (d.loc || 'field');
            return `${loc}: ${d.msg || JSON.stringify(d)}`;
          }).join(' | ');
        } else if (typeof errObj.detail === 'string') {
          msg = errObj.detail;
        } else if (errObj.message) {
          msg = errObj.message;
        }
      } catch(e) {}
      const err = new Error(msg || `HTTP ${res.status}`);
      err.status = res.status;
      err.detail = errObj?.detail;
      err.body = errObj;
      throw err;
    }
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) return res.json();
    return res.text();
  }





  function _headers(extra) {
    const h = { 'Content-Type': 'application/json' };
    const t = getToken();
    if (t) h['Authorization'] = 'Bearer ' + t;
    return Object.assign(h, extra || {});
  }

  async function apiGet(path) {
    const res = await fetch(API_BASE + path, { headers: _headers() });
    return _handle(res);
  }
  async function apiPost(path, body) {
    const res = await fetch(API_BASE + path, {
      method: 'POST',
      headers: _headers(),
      body: JSON.stringify(body || {})
    });
    return _handle(res);
  }
  async function apiPut(path, body) {
    const res = await fetch(API_BASE + path, {
      method: 'PUT',
      headers: _headers(),
      body: JSON.stringify(body || {})
    });
    return _handle(res);
  }
  async function apiDelete(path) {
    const res = await fetch(API_BASE + path, { method: 'DELETE', headers: _headers() });
    return _handle(res);
  }
  async function apiUpload(path, formData) {
    const h = {};
    const t = getToken();
    if (t) h['Authorization'] = 'Bearer ' + t;
    const res = await fetch(API_BASE + path, { method: 'POST', headers: h, body: formData });
    return _handle(res);
  }
  async function authPost(path, body) {
    const res = await fetch(API_BASE + path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
    return _handle(res);
  }
  async function publicGet(path, raw) {
    const res = await fetch(API_BASE + path);
    if (raw) { if (!res.ok) throw new Error('HTTP ' + res.status); return res.text(); }
    return _handle(res);
  }

  // ==========================================================================
  // 5. AUTH ACTIONS
  // ==========================================================================
  async function loginUser(username, password) {
    const data = await authPost('/api/auth/login', { username, password });
    if (data && data.access_token) setToken(data.access_token);
    return data;
  }
  async function registerUser(username, password) {
    return authPost('/api/auth/register', { username, password });
  }

  // ==========================================================================
  // 6. ANALYSIS
  // ==========================================================================
  async function runAnalysis(question, sessionId, parallel) {
    const body = { question, session_id: sessionId || getOrCreateSessionId() };
    if (typeof parallel === 'boolean') body.parallel = parallel;
    return apiPost('/api/analysis', body);
  }

  function streamAnalysis(question, sessionId, callbacks) {
    const cb = callbacks || {};
    const url = new URL(API_BASE + '/api/analysis/stream');
    url.searchParams.set('question', question);
    if (sessionId) url.searchParams.set('session_id', sessionId);
    const t = getToken();
    if (t) url.searchParams.set('token', t);
    let es;
    try { es = new EventSource(url.toString()); } catch(e) { cb.onError && cb.onError(e); return null; }
    es.onopen = () => cb.onStart && cb.onStart();
    es.onmessage = (ev) => {
      try {
        const d = JSON.parse(ev.data);
        if (d.done) { cb.onDone && cb.onDone(d); es.close(); }
        else if (d.token) { cb.onToken && cb.onToken(d.token, d); }
      } catch(e) {}
    };
    es.onerror = (e) => { cb.onError && cb.onError(e); es.close(); };
    return es;
  }

  // ==========================================================================
  // 7. HISTORY
  // ==========================================================================
  function getHistory() {
    try { return JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); } catch(e) { return []; }
  }
  function saveToHistory(entry) {
    const h = getHistory();
    h.unshift(Object.assign({ ts: new Date().toISOString() }, entry));
    if (h.length > HISTORY_MAX) h.length = HISTORY_MAX;
    try { localStorage.setItem(HISTORY_KEY, JSON.stringify(h)); } catch(e) {}
  }
  function clearHistory() {
    try { localStorage.removeItem(HISTORY_KEY); } catch(e) {}
  }
  function getSessionsFromHistory() {
    const h = getHistory();
    const map = {};
    h.forEach(e => {
      const sid = e.session_id || 'unknown';
      if (!map[sid]) map[sid] = { session_id: sid, first_ts: e.ts, last_ts: e.ts, count: 0, questions: [] };
      map[sid].count++;
      if (e.question) map[sid].questions.push(e.question);
      if (e.ts < map[sid].first_ts) map[sid].first_ts = e.ts;
      if (e.ts > map[sid].last_ts) map[sid].last_ts = e.ts;
    });
    return Object.values(map).sort((a,b) => b.last_ts.localeCompare(a.last_ts));
  }

  // ==========================================================================
  // 8. FORMATTERS
  // ==========================================================================
  function formatCurrency(v, currency) {
    if (v === null || v === undefined || isNaN(v)) return '—';
    const c = currency || 'USD';
    const abs = Math.abs(v);
    if (abs >= 1e9) return '$' + (v / 1e9).toFixed(2) + 'B';
    if (abs >= 1e6) return '$' + (v / 1e6).toFixed(2) + 'M';
    if (abs >= 1e3) return '$' + (v / 1e3).toFixed(1) + 'K';
    return new Intl.NumberFormat('en-US', { style: 'currency', currency: c, maximumFractionDigits: 0 }).format(v);
  }
  function formatNumber(v, decimals) {
    if (v === null || v === undefined || isNaN(v)) return '—';
    const abs = Math.abs(v);
    if (abs >= 1e9) return (v / 1e9).toFixed(decimals ?? 2) + 'B';
    if (abs >= 1e6) return (v / 1e6).toFixed(decimals ?? 2) + 'M';
    if (abs >= 1e3) return (v / 1e3).toFixed(decimals ?? 1) + 'K';
    return new Intl.NumberFormat('en-US', { maximumFractionDigits: decimals ?? 0 }).format(v);
  }
  function formatNumberFull(v) {
    if (v === null || v === undefined || isNaN(v)) return '—';
    return new Intl.NumberFormat('en-US').format(v);
  }
  function formatPercent(v, decimals) {
    if (v === null || v === undefined || isNaN(v)) return '—';
    return (v * 100).toFixed(decimals ?? 1) + '%';
  }
  function formatPercentRaw(v, decimals) {
    if (v === null || v === undefined || isNaN(v)) return '—';
    return v.toFixed(decimals ?? 1) + '%';
  }
  function formatDate(iso) {
    if (!iso) return '—';
    try { return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }); }
    catch(e) { return iso; }
  }
  function formatDateTime(iso) {
    if (!iso) return '—';
    try {
      const d = new Date(iso);
      return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' }) + ' ' +
             d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' });
    } catch(e) { return iso; }
  }
  function formatBytes(b) {
    if (!b && b !== 0) return '—';
    const u = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
    return b.toFixed(i > 0 ? 1 : 0) + ' ' + u[i];
  }
  function timeAgo(iso) {
    if (!iso) return '—';
    const d = new Date(iso).getTime();
    if (isNaN(d)) return '—';
    const s = Math.floor((Date.now() - d) / 1000);
    if (s < 5) return 'just now';
    if (s < 60) return s + 's ago';
    if (s < 3600) return Math.floor(s / 60) + 'm ago';
    if (s < 86400) return Math.floor(s / 3600) + 'h ago';
    if (s < 2592000) return Math.floor(s / 86400) + 'd ago';
    return Math.floor(s / 2592000) + 'mo ago';
  }
  function escapeHtml(s) {
    if (s === null || s === undefined) return '';
    return String(s)
      .replaceAll('&', '&amp;')
      .replaceAll('<', '&lt;')
      .replaceAll('>', '&gt;')
      .replaceAll('"', '&quot;')
      .replaceAll("'", '&#39;');
  }
  function getGreeting() {
    const h = new Date().getHours();
    if (h < 5)  return 'Working late';
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    if (h < 21) return 'Good evening';
    return 'Working late';
  }

  // ==========================================================================
  // 9. PROMETHEUS METRICS PARSER
  // ==========================================================================
  function parsePrometheus(text) {
    if (!text) return {};
    const lines = text.split('\n');
    const out = {};
    lines.forEach(line => {
      line = line.trim();
      if (!line || line.startsWith('#')) return;
      const m = line.match(/^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{[^}]*\})?\s+([0-9.eE+-]+)/);
      if (m) {
        const name = m[1];
        const val = parseFloat(m[2]);
        if (!isNaN(val)) {
          if (out[name] === undefined) out[name] = val;
          else if (Array.isArray(out[name])) out[name].push(val);
          else out[name] = [out[name], val];
        }
      }
    });
    return out;
  }

  // ==========================================================================
  // 10. CHART.JS THEME + RENDERER
  // ==========================================================================
  function chartTheme() {
    return {
      grid: 'rgba(138,180,214,0.08)',
      tick: '#8A9BB0',
      title: '#F0F2E9',
      tooltipBg: '#0A1828',
      tooltipBorder: 'rgba(138,180,214,0.28)',
      fontMono: "'JetBrains Mono', monospace",
      fontBody: "'Inter', sans-serif"
    };
  }

  function applyDefaults() {
    if (typeof Chart === 'undefined') return;
    const t = chartTheme();
    Chart.defaults.color = t.tick;
    Chart.defaults.font.family = t.fontBody;
    Chart.defaults.font.size = 11;
    Chart.defaults.borderColor = t.grid;
    Chart.defaults.plugins.tooltip = Object.assign(Chart.defaults.plugins.tooltip || {}, {
      backgroundColor: t.tooltipBg,
      borderColor: t.tooltipBorder,
      borderWidth: 1,
      titleColor: t.title,
      titleFont: { family: t.fontMono, size: 11, weight: '600' },
      bodyColor: t.title,
      bodyFont: { family: t.fontBody, size: 12 },
      padding: 10,
      cornerRadius: 6,
      displayColors: true,
      boxPadding: 4
    });
    Chart.defaults.plugins.legend = Object.assign(Chart.defaults.plugins.legend || {}, {
      labels: {
        color: t.tick,
        font: { family: t.fontMono, size: 10 },
        usePointStyle: true,
        padding: 12
      }
    });
  }

  const _chartInstances = {};

  function destroyChart(canvasId) {
    if (_chartInstances[canvasId]) {
      try { _chartInstances[canvasId].destroy(); } catch(e) {}
      delete _chartInstances[canvasId];
    }
  }

  function renderChart(canvasId, cfg) {
    if (typeof Chart === 'undefined') { console.warn('Chart.js not loaded'); return null; }
    const canvas = document.getElementById(canvasId);
    if (!canvas) return null;
    applyDefaults();
    destroyChart(canvasId);
    const type = cfg.type || 'line';
    const labels = cfg.labels || [];
    let datasets = cfg.datasets || [];

    // Auto-apply palette
    datasets = datasets.map((ds, i) => {
      const color = ds.color || CHART_PALETTE[i % CHART_PALETTE.length];
      const dim = ds.colorDim || CHART_PALETTE_DIM[i % CHART_PALETTE_DIM.length];
      const base = Object.assign({}, ds);
      if (type === 'line' || type === 'area') {
        base.borderColor = base.borderColor || color;
        base.backgroundColor = base.backgroundColor || (type === 'area' ? dim : 'transparent');
        base.pointBackgroundColor = base.pointBackgroundColor || color;
        base.pointBorderColor = base.pointBorderColor || '#0A1828';
        base.pointRadius = base.pointRadius ?? 3;
        base.pointHoverRadius = base.pointHoverRadius ?? 5;
        base.borderWidth = base.borderWidth ?? 2;
        base.tension = base.tension ?? 0.35;
        base.fill = base.fill ?? (type === 'area');
      } else if (type === 'bar') {
        if (!base.backgroundColor) {
          if (labels.length > 1 && datasets.length === 1) {
            base.backgroundColor = labels.map((_, j) => CHART_PALETTE[j % CHART_PALETTE.length]);
          } else {
            base.backgroundColor = color;
          }
        }
        base.borderColor = base.borderColor || 'transparent';
        base.borderRadius = base.borderRadius ?? 6;
        base.borderSkipped = false;
      } else if (type === 'doughnut' || type === 'pie') {
        base.backgroundColor = base.backgroundColor || CHART_PALETTE.slice(0, labels.length);
        base.borderColor = base.borderColor || '#0E2038';
        base.borderWidth = base.borderWidth ?? 2;
      } else if (type === 'radar') {
        base.borderColor = base.borderColor || color;
        base.backgroundColor = base.backgroundColor || dim;
        base.pointBackgroundColor = color;
        base.borderWidth = base.borderWidth ?? 2;
      }
      return base;
    });

    const chartType = type === 'area' ? 'line' : type;
    const opts = {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 700, easing: 'easeOutQuart' },
      plugins: {
        legend: {
          display: cfg.showLegend !== false && (type === 'doughnut' || type === 'pie' || datasets.length > 1),
          position: (type === 'doughnut' || type === 'pie') ? 'bottom' : 'top'
        }
      },
      scales: (type === 'doughnut' || type === 'pie' || type === 'radar') ? undefined : {
        x: {
          grid: { color: chartTheme().grid, drawBorder: false },
          ticks: { font: { family: chartTheme().fontMono, size: 10 } }
        },
        y: {
          grid: { color: chartTheme().grid, drawBorder: false },
          ticks: {
            font: { family: chartTheme().fontMono, size: 10 },
            callback: function(val) {
              if (cfg.yFormat === 'currency') return formatCurrency(val);
              if (cfg.yFormat === 'percent')  return formatPercentRaw(val);
              return formatNumber(val);
            }
          },
          beginAtZero: cfg.beginAtZero !== false
        }
      }
    };

    // Radar-specific
    if (type === 'radar') {
      opts.scales = {
        r: {
          grid: { color: chartTheme().grid },
          angleLines: { color: chartTheme().grid },
          pointLabels: { font: { family: chartTheme().fontMono, size: 10 }, color: chartTheme().tick },
          ticks: { display: false, backdropColor: 'transparent' }
        }
      };
    }

    // Doughnut cutout
    if (type === 'doughnut') {
      opts.cutout = cfg.cutout || '65%';
    }

    // Merge user opts
    const finalOpts = deepMerge(opts, cfg.options || {});
    const config = { type: chartType, data: { labels, datasets }, options: finalOpts };
    const chart = new Chart(canvas.getContext('2d'), config);
    _chartInstances[canvasId] = chart;
    return chart;
  }

  function deepMerge(a, b) {
    if (!b) return a;
    const out = Array.isArray(a) ? a.slice() : Object.assign({}, a);
    Object.keys(b).forEach(k => {
      if (b[k] && typeof b[k] === 'object' && !Array.isArray(b[k]) && a[k] && typeof a[k] === 'object') {
        out[k] = deepMerge(a[k], b[k]);
      } else {
        out[k] = b[k];
      }
    });
    return out;
  }

  // ==========================================================================
  // 11. SPARKLINE (canvas — lightweight, no Chart.js)
  // ==========================================================================
  function renderSparkline(canvasId, values, opts) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !values || values.length === 0) return;
    opts = opts || {};
    const color = opts.color || '#8AB4D6';
    const fill = opts.fill !== false;
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth || 90;
    const h = canvas.clientHeight || 32;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const ctx = canvas.getContext('2d');
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, w, h);

    const min = Math.min(...values);
    const max = Math.max(...values);
    const range = max - min || 1;
    const stepX = w / (values.length - 1 || 1);
    const pad = 2;
    const points = values.map((v, i) => ({
      x: i * stepX,
      y: pad + (h - pad * 2) - ((v - min) / range) * (h - pad * 2)
    }));

    // Fill area
    if (fill) {
      ctx.beginPath();
      ctx.moveTo(points[0].x, h);
      points.forEach(p => ctx.lineTo(p.x, p.y));
      ctx.lineTo(points[points.length - 1].x, h);
      ctx.closePath();
      const grad = ctx.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, color + '55');
      grad.addColorStop(1, color + '00');
      ctx.fillStyle = grad;
      ctx.fill();
    }
    // Line
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    points.forEach((p, i) => i === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y));
    ctx.stroke();
    // End dot
    const last = points[points.length - 1];
    ctx.beginPath();
    ctx.fillStyle = color;
    ctx.arc(last.x, last.y, 2.5, 0, Math.PI * 2);
    ctx.fill();
  }

  // ==========================================================================
  // 12. COUNT-UP ANIMATION
  // ==========================================================================
  function countUp(elId, target, opts) {
    const el = typeof elId === 'string' ? document.getElementById(elId) : elId;
    if (!el) return;
    opts = opts || {};
    const duration = opts.duration || 900;
    const decimals = opts.decimals || 0;
    const prefix = opts.prefix || '';
    const suffix = opts.suffix || '';
    const formatter = opts.format || null;
    const start = performance.now();
    const from = opts.from ?? 0;

    function tick(now) {
      const elapsed = now - start;
      const t = Math.min(1, elapsed / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      const cur = from + (target - from) * eased;
      let display;
      if (formatter) display = formatter(cur);
      else display = prefix + cur.toFixed(decimals).replace(/\B(?=(\d{3})+(?!\d))/g, ',') + suffix;
      el.textContent = display;
      if (t < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  // ==========================================================================
  // 13. TOASTS
  // ==========================================================================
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
  function showToast(msg, type, dur) {
    const host = ensureToastHost();
    const t = document.createElement('div');
    t.className = 'toast ' + (type || 'info');
    const icons = {
      success: 'fa-solid fa-circle-check',
      error:   'fa-solid fa-circle-xmark',
      warning: 'fa-solid fa-triangle-exclamation',
      info:    'fa-solid fa-circle-info'
    };
    t.innerHTML = `<i class="${icons[type] || icons.info}"></i><span>${escapeHtml(msg)}</span>`;
    host.appendChild(t);
    setTimeout(() => {
      t.style.transition = 'all 200ms ease-in';
      t.style.opacity = '0';
      t.style.transform = 'translateX(20px)';
      setTimeout(() => t.remove(), 250);
    }, dur || 3500);
  }
  const showSuccess = (m, d) => showToast(m, 'success', d);
  const showError   = (m, d) => showToast(m, 'error', d);
  const showWarning = (m, d) => showToast(m, 'warning', d);
  const showInfo    = (m, d) => showToast(m, 'info', d);

  // ==========================================================================
  // 14. LOADING / BUTTON STATES
  // ==========================================================================
  function showLoading(elId, msg) {
    const el = typeof elId === 'string' ? document.getElementById(elId) : elId;
    if (!el) return;
    el.innerHTML = `
      <div class="flex flex-col items-center justify-center p-6 gap-3">
        <div class="spinner spinner-lg"></div>
        <div class="text-muted text-sm">${escapeHtml(msg || 'Loading...')}</div>
      </div>`;
  }
  function hideLoading(elId) {
    const el = typeof elId === 'string' ? document.getElementById(elId) : elId;
    if (el) el.innerHTML = '';
  }
  function skeletonLoad(elId, rows) {
    const el = typeof elId === 'string' ? document.getElementById(elId) : elId;
    if (!el) return;
    let html = '';
    for (let i = 0; i < (rows || 3); i++) {
      html += `<div class="skeleton skeleton-line ${i % 2 ? 'short' : ''}"></div>`;
    }
    el.innerHTML = html;
  }
  function setButtonLoading(btn, txt) {
    if (typeof btn === 'string') btn = document.getElementById(btn);
    if (!btn) return;
    btn.dataset.origHtml = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner"></span><span>${escapeHtml(txt || 'Working...')}</span>`;
  }
  function resetButton(btn) {
    if (typeof btn === 'string') btn = document.getElementById(btn);
    if (!btn) return;
    if (btn.dataset.origHtml) { btn.innerHTML = btn.dataset.origHtml; delete btn.dataset.origHtml; }
    btn.disabled = false;
  }

  // ==========================================================================
  // 15. TABLE + CSV
  // ==========================================================================
  function renderTable(containerId, columns, rows) {
    const el = typeof containerId === 'string' ? document.getElementById(containerId) : containerId;
    if (!el) return;
    if (!rows || rows.length === 0) {
      el.innerHTML = `<div class="empty"><div class="empty-icon"><i class="fa-solid fa-table"></i></div><div class="empty-title">No data</div></div>`;
      return;
    }
    let html = '<div class="table-wrap"><table class="table"><thead><tr>';
    columns.forEach(c => {
      const label = typeof c === 'string' ? c : c.label;
      html += `<th${c.align ? ' style="text-align:' + c.align + '"' : ''}>${escapeHtml(label)}</th>`;
    });
    html += '</tr></thead><tbody>';
    rows.forEach(r => {
      html += '<tr>';
      columns.forEach(c => {
        const key = typeof c === 'string' ? c : c.key;
        let val = r[key];
        if (typeof c === 'object' && c.format) val = c.format(val, r);
        const cls = (typeof c === 'object' && c.class) ? ' class="' + c.class + '"' : '';
        html += `<td${cls}>${val === null || val === undefined ? '<span class="text-faint">—</span>' : val}</td>`;
      });
      html += '</tr>';
    });
    html += '</tbody></table></div>';
    el.innerHTML = html;
  }

  function exportCSV(columns, rows, filename) {
    const headers = columns.map(c => typeof c === 'string' ? c : c.label);
    const keys = columns.map(c => typeof c === 'string' ? c : c.key);
    const csv = [
      headers.map(h => `"${String(h).replaceAll('"','""')}"`).join(','),
      ...rows.map(r => keys.map(k => {
        const v = r[k];
        return `"${String(v === null || v === undefined ? '' : v).replaceAll('"','""')}"`;
      }).join(','))
    ].join('\n');
    const blob = new Blob([csv], { type: 'text/csv' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = (filename || 'export') + '.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  function exportChartPNG(canvasId, filename) {
    const c = document.getElementById(canvasId);
    if (!c) return;
    const link = document.createElement('a');
    link.href = c.toDataURL('image/png');
    link.download = (filename || canvasId) + '.png';
    link.click();
  }

  // ==========================================================================
  // 16. SIDEBAR (14-item)
  // ==========================================================================
  const NAV_ITEMS = [
    { group: 'MAIN PLATFORM', items: [
      { id: 'dashboard',   label: 'Dashboard',           icon: 'fa-grid-2',             href: 'dashboard.html' },
      { id: 'chat',        label: 'AI Analyst',          icon: 'fa-wand-magic-sparkles',href: 'chat.html', badge: 'AI HUB' },
      { id: 'databases',   label: 'Data Explorer',       icon: 'fa-database',           href: 'databases.html' }
    ]},
    { group: 'WORKSPACE & DATA', items: [
      { id: 'documents',   label: 'Document Center',     icon: 'fa-file-lines',         href: 'documents.html' },
      { id: 'reports',     label: 'Report Studio',       icon: 'fa-file-invoice',       href: 'reports.html' },
      { id: 'governance',  label: 'Governance & System', icon: 'fa-shield-halved',      href: '/pages/governance.html' }
    ]}
  ];



  function buildSidebar(activePage) {
    const mount = document.getElementById('sidebar-mount');
    if (!mount) return;
    const username = getUsernameFromToken() || 'User';
    const initial = (username[0] || 'U').toUpperCase();

    let html = `
      <aside class="sidebar">
        <div class="sidebar-brand">
          <div class="sidebar-brand-logo"><i class="fa-solid fa-layer-group"></i></div>
          <div class="sidebar-brand-text">LUMINA</div>
          <div class="sidebar-brand-badge">AI</div>
        </div>
    `;
    NAV_ITEMS.forEach(g => {
      html += `<div class="sidebar-group"><div class="sidebar-group-label">${g.group}</div></div>`;
      html += '<ul class="sidebar-nav">';
      g.items.forEach(it => {
        const active = it.id === activePage ? ' active' : '';
        const badge = it.badge ? `<span class="sidebar-item-badge ${it.badge === 'NEW' ? 'new' : ''}">${it.badge}</span>` : '';
        html += `<li><a href="${it.href}" class="sidebar-item${active}" data-page="${it.id}">
          <i class="fa-solid ${it.icon}"></i><span>${it.label}</span>${badge}
        </a></li>`;
      });
      html += '</ul>';
    });
    html += `
        <div class="sidebar-footer">
          <div class="sidebar-avatar">${escapeHtml(initial)}</div>
          <div class="sidebar-user">
            <div class="sidebar-user-name">${escapeHtml(username)}</div>
            <div class="sidebar-user-role">Analyst</div>
          </div>
          <a href="#" class="sidebar-logout" id="btn-logout" data-tip="Logout"><i class="fa-solid fa-arrow-right-from-bracket"></i></a>
        </div>
      </aside>
    `;
    mount.outerHTML = html;
    const logoutBtn = document.getElementById('btn-logout');
    if (logoutBtn) logoutBtn.addEventListener('click', (e) => { e.preventDefault(); logout(); });
  }

  function setSidebarActive(pageId) {
    document.querySelectorAll('.sidebar-item').forEach(el => el.classList.remove('active'));
    const el = document.querySelector(`.sidebar-item[data-page="${pageId}"]`);
    if (el) el.classList.add('active');
  }

  // ==========================================================================
  // 17. TOPBAR
  // ==========================================================================
  function buildTopbar(opts) {
    const mount = document.getElementById('topbar-mount');
    if (!mount) return;
    opts = opts || {};
    const crumb = opts.breadcrumb || [{label: 'Home'}, {label: 'Page', current: true}];
    let crumbHtml = crumb.map((c, i) => {
      const cls = c.current ? 'current' : '';
      const sep = i > 0 ? '<span class="sep">/</span>' : '';
      return `${sep}<span class="${cls}">${escapeHtml(c.label)}</span>`;
    }).join('');

    mount.outerHTML = `
      <header class="topbar">
        <div class="topbar-breadcrumb">${crumbHtml}</div>
        <div class="topbar-search" id="cmd-open-btn">
          <i class="fa-solid fa-magnifying-glass"></i>
          <span>Search or jump to...</span>
          <span class="kbd">Ctrl+K</span>
        </div>
        <div class="topbar-actions">
          <div class="dropdown">
            <button class="topbar-btn" data-tip="Notifications" id="topbar-notif">
              <i class="fa-regular fa-bell"></i>
              <span class="notif-badge"></span>
            </button>
          </div>
          <div class="dropdown">
            <button class="topbar-btn" data-tip="Settings" id="topbar-settings">
              <i class="fa-solid fa-gear"></i>
            </button>
          </div>
          <div class="dropdown" id="topbar-user-dd">
            <button class="topbar-btn" data-tip="Account" id="topbar-user-btn">
              <i class="fa-solid fa-user-circle"></i>
            </button>
          </div>
        </div>
      </header>
    `;
    const cmdBtn = document.getElementById('cmd-open-btn');
    if (cmdBtn) cmdBtn.addEventListener('click', openCommandPalette);
    const userBtn = document.getElementById('topbar-user-btn');
    if (userBtn) userBtn.addEventListener('click', toggleUserDropdown);
    const notifBtn = document.getElementById('topbar-notif');
    if (notifBtn) notifBtn.addEventListener('click', toggleNotifDropdown);
    const settingsBtn = document.getElementById('topbar-settings');
    if (settingsBtn) settingsBtn.addEventListener('click', toggleSettingsDropdown);
    document.addEventListener('click', (e) => {
      document.querySelectorAll('.topbar .dropdown').forEach(dd => {
        if (!dd.contains(e.target)) {
          const menu = dd.querySelector('.dropdown-menu');
          if (menu) menu.remove();
        }
      });
    });
  }

  function toggleUserDropdown(e) {
    e.stopPropagation();
    const btn = document.getElementById('topbar-user-btn');
    const parent = btn.parentElement;
    document.querySelectorAll('.topbar .dropdown-menu').forEach(m => { if (m.parentElement !== parent) m.remove(); });
    let menu = parent.querySelector('.dropdown-menu');
    if (menu) { menu.remove(); return; }
    const username = getUsernameFromToken() || 'User';
    menu = document.createElement('div');
    menu.className = 'dropdown-menu';
    menu.style.width = '240px';
    menu.innerHTML = `
      <div class="dropdown-label">Signed in as</div>
      <div class="dropdown-item" style="cursor:default"><i class="fa-solid fa-user"></i><span>${escapeHtml(username)}</span></div>
      <div class="dropdown-divider"></div>
      <a href="monitoring.html" class="dropdown-item"><i class="fa-solid fa-wave-square"></i><span>Monitoring</span></a>
      <a href="/pages/governance.html" class="dropdown-item"><i class="fa-solid fa-shield-halved"></i><span>Governance</span></a>
      <div class="dropdown-item" onclick="LuminaApp.showShortcutsModal()"><i class="fa-solid fa-keyboard"></i><span>Shortcuts</span><span class="ml-auto kbd">?</span></div>
      <div class="dropdown-divider"></div>
      <div class="dropdown-item" onclick="LuminaApp.logout()" style="color:var(--red)"><i class="fa-solid fa-arrow-right-from-bracket"></i><span>Sign out</span></div>
    `;
    parent.appendChild(menu);
  }

  function toggleNotifDropdown(e) {
    e.stopPropagation();
    const btn = document.getElementById('topbar-notif');
    const parent = btn.parentElement;
    document.querySelectorAll('.topbar .dropdown-menu').forEach(m => { if (m.parentElement !== parent) m.remove(); });
    let menu = parent.querySelector('.dropdown-menu');
    if (menu) { menu.remove(); return; }
    const history = getHistory().slice(0, 5);
    menu = document.createElement('div');
    menu.className = 'dropdown-menu';
    menu.style.width = '340px';
    let items = '';
    if (history.length === 0) {
      items = `<div class="empty" style="padding:24px 12px">
        <div class="empty-icon" style="font-size:24px"><i class="fa-regular fa-bell-slash"></i></div>
        <div class="empty-desc text-xs">No recent activity</div>
      </div>`;
    } else {
      items = history.map(h => `
        <a href="chat.html" class="dropdown-item">
          <i class="fa-solid fa-comment-dots" style="color:var(--blue)"></i>
          <div style="flex:1;min-width:0">
            <div class="truncate" style="font-size:12px">${escapeHtml(h.question || 'Analysis')}</div>
            <div style="font-family:var(--f-mono);font-size:10px;color:var(--ink-faint);text-transform:uppercase;margin-top:2px">${timeAgo(h.ts)}</div>
          </div>
        </a>
      `).join('');
    }
    menu.innerHTML = `<div class="dropdown-label">Recent activity</div>${items}
      <div class="dropdown-divider"></div>
      <a href="chat.html" class="dropdown-item"><i class="fa-solid fa-list"></i><span>View all history</span></a>`;
    parent.appendChild(menu);
  }

  function toggleSettingsDropdown(e) {
    e.stopPropagation();
    const btn = document.getElementById('topbar-settings');
    const parent = btn.parentElement;
    document.querySelectorAll('.topbar .dropdown-menu').forEach(m => { if (m.parentElement !== parent) m.remove(); });
    let menu = parent.querySelector('.dropdown-menu');
    if (menu) { menu.remove(); return; }
    menu = document.createElement('div');
    menu.className = 'dropdown-menu';
    menu.style.width = '260px';
    menu.innerHTML = `
      <div class="dropdown-label">Preferences</div>
      <a href="/pages/governance.html" class="dropdown-item"><i class="fa-solid fa-shield-halved"></i><span>Governance &amp; PII</span></a>
      <a href="monitoring.html" class="dropdown-item"><i class="fa-solid fa-wave-square"></i><span>System monitor</span></a>
      <a href="llm.html" class="dropdown-item"><i class="fa-solid fa-brain"></i><span>LLM providers</span></a>
      <a href="mcp.html" class="dropdown-item"><i class="fa-solid fa-plug"></i><span>MCP tools</span></a>
      <div class="dropdown-divider"></div>
      <div class="dropdown-item" onclick="LuminaApp.showShortcutsModal()"><i class="fa-solid fa-keyboard"></i><span>Keyboard shortcuts</span><span class="ml-auto kbd">?</span></div>
      <div class="dropdown-item" onclick="LuminaApp.openCommandPalette()"><i class="fa-solid fa-magnifying-glass"></i><span>Command palette</span><span class="ml-auto kbd">Ctrl+K</span></div>
    `;
    parent.appendChild(menu);
  }






   

  // ==========================================================================
  // 18. COMMAND PALETTE (Ctrl+K)
  // ==========================================================================
  const CMD_ITEMS = [
    { group: 'NAVIGATE', items: [
      { icon: 'fa-grid-2', label: 'Dashboard', hint: 'G D', action: () => location.href = 'dashboard.html' },
      { icon: 'fa-comment-dots', label: 'AI Chat', hint: 'G C', action: () => location.href = 'chat.html' },
      { icon: 'fa-chart-column', label: 'Analytics', hint: 'G A', action: () => location.href = 'analytics.html' },
      { icon: 'fa-chart-line', label: 'Forecasting', action: () => location.href = 'forecasting.html' },
      { icon: 'fa-users', label: 'Customers', action: () => location.href = 'customers.html' },
      { icon: 'fa-radar', label: 'Anomaly Detection', action: () => location.href = 'anomaly.html' },
      { icon: 'fa-flask', label: 'Advanced Analytics', action: () => location.href = 'advanced.html' },
      { icon: 'fa-diagram-project', label: 'Knowledge Graph', action: () => location.href = 'graph.html' },
      { icon: 'fa-database', label: 'Databases', action: () => location.href = 'databases.html' },
      { icon: 'fa-file-lines', label: 'Documents', action: () => location.href = 'documents.html' },
      { icon: 'fa-file-invoice', label: 'Reports', action: () => location.href = 'reports.html' },
      { icon: 'fa-brain', label: 'LLM Hub', action: () => location.href = 'llm.html' },
      { icon: 'fa-plug', label: 'MCP Tools', action: () => location.href = 'mcp.html' },
      { icon: 'fa-wave-square', label: 'Monitoring', action: () => location.href = 'monitoring.html' },
      { icon: 'fa-microphone', label: 'Voice', action: () => location.href = 'voice.html' },
      { icon: 'fa-shield-halved', label: 'Governance', action: () => location.href = '/pages/governance.html' }
    ]},
    { group: 'ACTIONS', items: [
      { icon: 'fa-arrows-rotate', label: 'Refresh page', hint: 'R', action: () => location.reload() },
      { icon: 'fa-arrow-right-from-bracket', label: 'Sign out', action: logout }
    ]}
  ];

  function openCommandPalette() {
    if (document.getElementById('cmd-backdrop')) return;
    const backdrop = document.createElement('div');
    backdrop.id = 'cmd-backdrop';
    backdrop.className = 'cmd-backdrop';
    backdrop.innerHTML = `
      <div class="cmd-palette" onclick="event.stopPropagation()">
        <div class="cmd-input-wrap">
          <i class="fa-solid fa-magnifying-glass"></i>
          <input type="text" class="cmd-input" id="cmd-input" placeholder="Type a command or search..." autofocus>
          <span class="cmd-esc">ESC</span>
        </div>
        <div class="cmd-list" id="cmd-list"></div>
      </div>
    `;
    backdrop.addEventListener('click', closeCommandPalette);
    document.body.appendChild(backdrop);
    renderCmdList('');
    const input = document.getElementById('cmd-input');
    let sel = 0;
    input.addEventListener('input', (e) => { sel = 0; renderCmdList(e.target.value); });
    input.addEventListener('keydown', (e) => {
      const items = document.querySelectorAll('.cmd-item');
      if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(items.length - 1, sel + 1); highlightCmd(sel); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, sel - 1); highlightCmd(sel); }
      else if (e.key === 'Enter') { e.preventDefault(); if (items[sel]) items[sel].click(); }
      else if (e.key === 'Escape') { closeCommandPalette(); }
    });
    input.focus();
  }
  function closeCommandPalette() {
    const b = document.getElementById('cmd-backdrop');
    if (b) b.remove();
  }
  function highlightCmd(idx) {
    document.querySelectorAll('.cmd-item').forEach((el, i) => el.classList.toggle('active', i === idx));
    const active = document.querySelector('.cmd-item.active');
    if (active) active.scrollIntoView({block: 'nearest'});
  }
  function renderCmdList(query) {
    const list = document.getElementById('cmd-list');
    if (!list) return;
    const q = (query || '').toLowerCase().trim();
    let html = '';
    CMD_ITEMS.forEach(g => {
      const filtered = g.items.filter(it => !q || it.label.toLowerCase().includes(q));
      if (filtered.length === 0) return;
      html += `<div class="cmd-group-label">${g.group}</div>`;
      filtered.forEach(it => {
        html += `<div class="cmd-item" data-action="${escapeHtml(it.label)}">
          <i class="fa-solid ${it.icon}"></i>
          <span class="cmd-item-title">${escapeHtml(it.label)}</span>
          ${it.hint ? `<span class="cmd-item-hint">${it.hint}</span>` : ''}
        </div>`;
      });
    });
    if (!html) html = `<div class="empty"><div class="empty-desc">No results for "${escapeHtml(query)}"</div></div>`;
    list.innerHTML = html;
    // Wire up clicks
    document.querySelectorAll('.cmd-item').forEach(el => {
      el.addEventListener('click', () => {
        const label = el.dataset.action;
        CMD_ITEMS.forEach(g => g.items.forEach(it => {
          if (it.label === label) { closeCommandPalette(); it.action(); }
        }));
      });
    });
    highlightCmd(0);
  }

  function showShortcutsModal() {
    // Close user dropdown
    document.querySelectorAll('.dropdown-menu').forEach(el => el.remove());
    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop';
    backdrop.innerHTML = `
      <div class="modal" onclick="event.stopPropagation()">
        <div class="modal-header">
          <div class="modal-title">Keyboard shortcuts</div>
          <button class="modal-close" onclick="this.closest('.modal-backdrop').remove()"><i class="fa-solid fa-xmark"></i></button>
        </div>
        <div class="grid gap-2">
          <div class="flex justify-between items-center p-2"><span>Open command palette</span><span><kbd>Ctrl</kbd> + <kbd>K</kbd></span></div>
          <div class="flex justify-between items-center p-2"><span>Refresh page</span><span><kbd>R</kbd></span></div>
          <div class="flex justify-between items-center p-2"><span>Go to Dashboard</span><span><kbd>G</kbd> <kbd>D</kbd></span></div>
          <div class="flex justify-between items-center p-2"><span>Go to Chat</span><span><kbd>G</kbd> <kbd>C</kbd></span></div>
          <div class="flex justify-between items-center p-2"><span>Go to Analytics</span><span><kbd>G</kbd> <kbd>A</kbd></span></div>
          <div class="flex justify-between items-center p-2"><span>Show shortcuts</span><span><kbd>?</kbd></span></div>
        </div>
      </div>
    `;
    backdrop.addEventListener('click', () => backdrop.remove());
    document.body.appendChild(backdrop);
  }

  // ==========================================================================
  // 19. GLOBAL KEYBOARD SHORTCUTS
  // ==========================================================================
  function initShortcuts() {
    let gKeyBuffer = null;
    let gKeyTimer = null;
    document.addEventListener('keydown', (e) => {
      // Skip if typing
      const tag = (e.target.tagName || '').toLowerCase();
      const isInput = tag === 'input' || tag === 'textarea' || e.target.isContentEditable;
      // Ctrl+K opens cmd palette (works even in inputs)
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault(); openCommandPalette(); return;
      }
      if (isInput) return;
      if (e.key === '?') { showShortcutsModal(); return; }
      if (e.key.toLowerCase() === 'r' && !e.ctrlKey && !e.metaKey) {
        location.reload(); return;
      }
      // G-prefix nav
      if (e.key.toLowerCase() === 'g') {
        gKeyBuffer = 'g';
        clearTimeout(gKeyTimer);
        gKeyTimer = setTimeout(() => gKeyBuffer = null, 1200);
        return;
      }
      if (gKeyBuffer === 'g') {
        const k = e.key.toLowerCase();
        const map = { d: 'dashboard.html', c: 'chat.html', a: 'analytics.html', f: 'forecasting.html', m: 'monitoring.html' };
        if (map[k]) { location.href = map[k]; }
        gKeyBuffer = null;
      }
    });
  }

  // ==========================================================================
  // 20. HEALTH
  // ==========================================================================
  async function getHealthStatus() {
    try {
      const data = await publicGet('/health');
      return { status: data.status || 'ok', components: data.components || {}, ok: true };
    } catch(e) {
      return { status: 'offline', components: {}, ok: false };
    }
  }

  // ==========================================================================
  // 21. AUTO-REFRESH SCHEDULER
  // ==========================================================================
  function autoRefresh(interval, callback) {
    let timer = null;
    let paused = false;
    function tick() {
      if (paused) return;
      try { callback(); } catch(e) { console.error(e); }
    }
    function start() { stop(); timer = setInterval(tick, interval); }
    function stop() { if (timer) clearInterval(timer); timer = null; }
    function pause() { paused = true; }
    function resume() { paused = false; }
    // Pause when tab hidden, resume when visible
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) pause();
      else { resume(); tick(); }
    });
    start();
    return { start, stop, pause, resume, tick };
  }

  // ==========================================================================
  // 22. TIMESTAMP AUTO-REFRESHER
  // ==========================================================================
  function refreshTimestamps() {
    document.querySelectorAll('[data-time-ago]').forEach(el => {
      const iso = el.getAttribute('data-time-ago');
      el.textContent = timeAgo(iso);
    });
  }

  // ==========================================================================
  // 23. AUTO-INIT
  // ==========================================================================
  document.addEventListener('DOMContentLoaded', () => {
    // Require auth?
    if (document.body.dataset.requireAuth === 'true') {
      if (!requireAuth()) return;
    }
    // Auto-build sidebar
    const page = document.body.dataset.page || '';
    if (document.getElementById('sidebar-mount')) buildSidebar(page);
    // Auto-build topbar
    if (document.getElementById('topbar-mount')) {
      let crumb = [{label: 'Home'}];
      if (page) crumb.push({label: page.charAt(0).toUpperCase() + page.slice(1), current: true});
      buildTopbar({ breadcrumb: crumb });
    }
    // Global keyboard shortcuts
    initShortcuts();
    // Refresh relative timestamps every 30s
    setInterval(refreshTimestamps, 30000);
  });

  // ==========================================================================
  // 24. EXPORT PUBLIC API
  // ==========================================================================
  global.LuminaApp = {
    // config
    API_BASE, CHART_PALETTE, CHART_PALETTE_DIM,
    // auth
    getToken, setToken, clearToken, isAuthenticated, getUsernameFromToken, requireAuth, logout,
    // session
    generateSessionId, getOrCreateSessionId, newSessionId,
    // api
    apiGet, apiPost, apiPut, apiDelete, apiUpload, authPost, publicGet,
    // auth actions
    loginUser, registerUser,
    // analysis
    runAnalysis, streamAnalysis,
    // history
    saveToHistory, getHistory, clearHistory, getSessionsFromHistory,
    // formatters
    formatCurrency, formatNumber, formatNumberFull, formatPercent, formatPercentRaw,
    formatDate, formatDateTime, formatBytes, timeAgo, escapeHtml, getGreeting,
    // metrics
    parsePrometheus,
    // charts
    renderChart, destroyChart, renderSparkline, exportChartPNG,
    // animation
    countUp,
    // toasts
    showToast, showSuccess, showError, showWarning, showInfo,
    // loading
    showLoading, hideLoading, skeletonLoad, setButtonLoading, resetButton,
    // table + csv
    renderTable, exportCSV,
    // sidebar / topbar
    buildSidebar, setSidebarActive, buildTopbar,
    // health
    getHealthStatus,
    // scheduler
    autoRefresh, refreshTimestamps,
    // cmd palette
    openCommandPalette, closeCommandPalette,
    // modal helper
    showShortcutsModal
  };

  // Backward-compat: also expose top-level (used by many existing pages)
  Object.keys(global.LuminaApp).forEach(k => { if (!global[k]) global[k] = global.LuminaApp[k]; });

})(window);


