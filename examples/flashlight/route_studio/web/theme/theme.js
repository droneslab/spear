/*
Copyright (c) 2025 The SPEAR Development Team
Copyright (c) 2022 Intel
Theme assets reused from Lightning sequence_review.
*/
/* Apply before CSS paints. Preference is shared by every local viewer page. */
(() => {
  const key = 'lightning-review-theme';
  let saved;
  try {
    saved = localStorage.getItem(key);
  } catch {
    /* Storage may be disabled. */
  }
  function apply(theme, persist = false) {
    document.documentElement.dataset.theme = theme;
    if (persist) {
      try {
        localStorage.setItem(key, theme);
      } catch {}
    }
    for (const button of document.querySelectorAll('[data-theme-toggle]')) {
      button.textContent = theme === 'light' ? 'Dark mode' : 'Light mode';
      button.setAttribute('aria-label', `Switch to ${theme === 'light' ? 'dark' : 'light'} mode`);
      button.removeAttribute('aria-pressed');
    }
    window.dispatchEvent(new CustomEvent('themechange', { detail: theme }));
  }
  // Keep the selected graphite design as the default. Light mode is an
  // explicit local choice, not an unrequested change with the OS appearance.
  apply(['light', 'dark'].includes(saved) ? saved : 'dark');
  document.addEventListener('DOMContentLoaded', () => {
    apply(document.documentElement.dataset.theme);
    document
      .querySelectorAll('[data-theme-toggle]')
      .forEach((button) =>
        button.addEventListener('click', () =>
          apply(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light', true)
        )
      );
  });
  window.addEventListener('storage', (event) => {
    if (event.key === key)
      apply(['light', 'dark'].includes(event.newValue) ? event.newValue : 'dark');
  });
})();
