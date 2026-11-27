// Text size and colours. Shared with Public Domain Finder (same keys), so a
// choice made on one page applies across the whole site. Stored only in this browser.
{
  const root = document.documentElement;
  const store = {
    get(k){ try { return localStorage.getItem('pdf-' + k); } catch(e) { return null; } },
    set(k, v){ try { localStorage.setItem('pdf-' + k, v); } catch(e) {} }
  };
  const SIZES = [1, 1.25, 1.5, 1.75, 2, 2.5];
  let i = Math.max(0, SIZES.indexOf(Number(store.get('size')) || 1));
  const colours = store.get('colours') || '';
  if (colours) root.dataset.colours = colours;
  root.style.setProperty('--scale', SIZES[i]);

  document.addEventListener('DOMContentLoaded', () => {
    const now = document.getElementById('size-now');
    const smaller = document.getElementById('smaller');
    const larger = document.getElementById('larger');
    const sel = document.getElementById('colours');
    const status = document.getElementById('settings-status');
    if (!now) return;
    const apply = announce => {
      root.style.setProperty('--scale', SIZES[i]);
      now.textContent = Math.round(SIZES[i] * 100) + '%';
      smaller.disabled = i === 0;
      larger.disabled = i === SIZES.length - 1;
      store.set('size', SIZES[i]);
      if (announce && status) status.textContent = 'Text size ' + now.textContent;
    };
    smaller.addEventListener('click', () => { if (i > 0) { i--; apply(true); } });
    larger.addEventListener('click', () => { if (i < SIZES.length - 1) { i++; apply(true); } });
    sel.value = colours;
    sel.addEventListener('change', () => {
      if (sel.value) root.dataset.colours = sel.value; else delete root.dataset.colours;
      store.set('colours', sel.value);
    });
    apply(false);
  });
}
