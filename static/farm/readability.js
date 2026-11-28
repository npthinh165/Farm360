/* V13.2: local text-size preference; no server or account mutation. */
(() => {
  'use strict';
  const key = 'farm360.fontScale.v1';
  const root = document.documentElement;
  const normalize = raw => {
    if (raw === null || raw === undefined || raw === '') return 100;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.min(140, Math.max(90, Math.round(n / 5) * 5)) : 100;
  };
  let value = 100;
  try { value = normalize(localStorage.getItem(key)); } catch (_) { /* storage may be disabled */ }
  const apply = (raw, save = false) => {
    value = normalize(raw);
    root.style.setProperty('--farm-font-scale', String(value / 100));
    const input = document.getElementById('farm-font-size');
    const output = document.getElementById('farm-font-value');
    if (input) { input.value = String(value); input.setAttribute('aria-valuetext', `${value}%`); }
    if (output) output.textContent = `${value}%`;
    if (save) { try { localStorage.setItem(key, String(value)); } catch (_) {} }
  };
  apply(value);
  document.addEventListener('DOMContentLoaded', () => {
    const control = document.getElementById('font-size-control');
    const input = document.getElementById('farm-font-size');
    if (!control || !input) return;
    apply(value);
    control.hidden = false;
    root.setAttribute('data-font-control', '');
    input.addEventListener('input', () => apply(input.value, true));
    document.getElementById('farm-font-reset').addEventListener('click', () => apply(100, true));
  });
  window.addEventListener('storage', event => { if (event.key === key || event.key === null) apply(event.newValue); });
})();
