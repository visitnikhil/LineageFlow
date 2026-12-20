/* Power BI-style dashboard tooltips with keyboard focus and text-only content. */
(() => {
  'use strict';

  const tooltip = document.createElement('div');
  tooltip.className = 'pbi-tooltip';
  tooltip.id = 'portalTooltip';
  tooltip.setAttribute('role', 'tooltip');
  tooltip.setAttribute('aria-hidden', 'true');
  document.body.appendChild(tooltip);

  let activeTarget = null;
  let focusedTarget = null;
  let pinned = false;

  const findTarget = node => node instanceof Element ? node.closest('[data-tooltip-title], [data-tooltip-content], [data-tooltip]') : null;

  function setDescribedBy(target, enabled) {
    if (!target) return;
    const ids = (target.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean).filter(id => id !== tooltip.id);
    if (enabled) ids.push(tooltip.id);
    if (ids.length) target.setAttribute('aria-describedby', [...new Set(ids)].join(' '));
    else target.removeAttribute('aria-describedby');
  }

  function position(target) {
    if (!target || !tooltip.classList.contains('is-visible')) return;
    const r = target.getBoundingClientRect();
    const margin = 8;
    const w = tooltip.offsetWidth, h = tooltip.offsetHeight;
    const clamp = (v, max) => Math.max(margin, Math.min(v, Math.max(margin, max)));
    // Prefer beside the card, then below/above; never extend outside the viewport.
    let left, top;
    if (r.right + margin + w <= innerWidth - margin) {
      left = r.right + margin; top = r.top;
    } else if (r.left - margin - w >= margin) {
      left = r.left - margin - w; top = r.top;
    } else {
      left = r.left;
      top = (r.bottom + margin + h <= innerHeight - margin || r.top < h + margin)
        ? r.bottom + margin : r.top - h - margin;
    }
    tooltip.style.left = `${Math.round(clamp(left, innerWidth - w - margin))}px`;
    tooltip.style.top = `${Math.round(clamp(top, innerHeight - h - margin))}px`;
  }

  function createTable(data, limit = Infinity) {
    const table = document.createElement('table');
    const head = table.createTHead().insertRow();
    (data.h || []).forEach(value => {
      const cell = document.createElement('th');
      cell.scope = 'col'; cell.textContent = value; head.appendChild(cell);
    });
    const tbody = table.createTBody();
    (data.r || []).slice(0, limit).forEach((cells, i) => {
      const tr = tbody.insertRow();
      cells.forEach((value, j) => {
        const cell = tr.insertCell();
        cell.textContent = value;
        if (data.full?.[i]?.[j]) cell.title = data.full[i][j];
      });
    });
    return table;
  }

  // A local list, not a link to another module. Build the full table only on demand.
  const listDialog = document.createElement('dialog');
  listDialog.className = 'pbi-record-dialog';
  listDialog.setAttribute('aria-labelledby', 'pbi-record-title');
  document.body.appendChild(listDialog);
  listDialog.addEventListener('click', event => {
    if (event.target !== listDialog) return;
    const r = listDialog.getBoundingClientRect();
    if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) listDialog.close();
  });
  function expandList(target, data) {
    pinned = false;
    hide(true);
    listDialog.replaceChildren();
    const header = document.createElement('div'); header.className = 'pbi-record-header';
    const title = document.createElement('h2'); title.id = 'pbi-record-title';
    title.textContent = `${target.dataset.tooltipTitle} — ${data.r.length} entries`;
    const close = document.createElement('button'); close.type = 'button'; close.textContent = 'Close';
    close.addEventListener('click', () => listDialog.close());
    header.append(title, close);
    const scroll = document.createElement('div'); scroll.className = 'pbi-record-scroll';
    scroll.appendChild(createTable(data));
    listDialog.append(header, scroll);
    listDialog.showModal();
  }

  function show(target) {
    if (!target) return;
    const title = target.getAttribute('data-tooltip-title') || '';
    const body = target.getAttribute('data-tooltip-content') || target.getAttribute('data-tooltip') || '';
    if (!title && !body) return;
    if (pinned && activeTarget !== target) return;
    if (activeTarget !== target) {
      setDescribedBy(activeTarget, false);
      activeTarget = target;
    }
    tooltip.replaceChildren();
    if (title) {
      const heading = document.createElement('div');
      heading.className = 'pbi-tooltip-header';
      heading.textContent = title + (target.dataset.tooltipValue ? ` — ${target.dataset.tooltipValue}` : "");
      tooltip.appendChild(heading);
    }
    if (target.dataset.tip) {
      let data;
      try { data = JSON.parse(target.dataset.tip); } catch { data = {h: [], r: [], n: 0}; }
      const table = createTable(data, 5);
      tooltip.appendChild(table);
      if (data.r.length > 5) {
        const more = document.createElement('button');
        more.type = 'button'; more.className = 'pbi-view-more';
        more.textContent = `+${data.r.length - 5} more — View More`;
        more.addEventListener('click', () => expandList(target, data));
        tooltip.appendChild(more);
      }
    } else if (body) {
      const content = document.createElement('div');
      content.className = 'pbi-tooltip-body';
      content.textContent = body;
      tooltip.appendChild(content);
    }
    tooltip.classList.add('is-visible');
    tooltip.classList.toggle('is-pinned', pinned);
    tooltip.setAttribute('aria-hidden', 'false');
    setDescribedBy(target, true);
    position(target);
  }

  function hide(force = false) {
    if (!activeTarget || (pinned && !force) || (focusedTarget === activeTarget && !force)) return;
    setDescribedBy(activeTarget, false);
    activeTarget = null;
    tooltip.classList.remove('is-visible', 'is-pinned');
    tooltip.setAttribute('aria-hidden', 'true');
  }

  document.addEventListener('pointerover', event => {
    const target = findTarget(event.target);
    if (target) show(target);
  });
  document.addEventListener('pointerout', event => {
    const target = findTarget(event.target);
    if (!target || (event.relatedTarget instanceof Node && target.contains(event.relatedTarget))) return;
    if (focusedTarget !== target) hide();
  });
  document.addEventListener('focusin', event => {
    const target = findTarget(event.target);
    if (target) {
      focusedTarget = target;
      show(target);
    }
  });
  document.addEventListener('focusout', event => {
    const target = findTarget(event.target);
    if (!target || (event.relatedTarget instanceof Node && target.contains(event.relatedTarget))) return;
    if (focusedTarget === target) focusedTarget = null;
    hide();
  });
  document.addEventListener('click', event => {
    const target = findTarget(event.target);
    if (tooltip.contains(event.target)) return;
    if (!target) {
      pinned = false;
      tooltip.classList.remove('is-pinned');
      hide(true);
      return;
    }
    const wasSame = pinned && activeTarget === target;
    pinned = false;
    show(target);
    pinned = !wasSame;
    tooltip.classList.toggle('is-pinned', pinned);
  });
  document.addEventListener('keydown', event => {
    const target = findTarget(event.target);
    if (target && (event.key === 'Enter' || event.key === ' ') && event.target === target) {
      event.preventDefault(); target.click();
    }
    if (event.key === 'Escape') {
      pinned = false;
      focusedTarget = null;
      hide(true);
    }
  });
  window.addEventListener('resize', () => position(activeTarget), { passive: true });
  window.addEventListener('scroll', () => position(activeTarget), { passive: true, capture: true });
})();
