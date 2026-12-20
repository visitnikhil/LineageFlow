(() => {
  document.querySelectorAll('.slicers').forEach(form => {
    let timer;
    form.addEventListener('change', e => { if (e.target.tagName === 'SELECT') form.requestSubmit(); });
    form.querySelector('[type=search]')?.addEventListener('input', () => {
      clearTimeout(timer); timer = setTimeout(() => form.requestSubmit(), 600);
    });
  });
  document.querySelector('.lineage-picker')?.addEventListener('change', e => {
    if (!e.target.matches('[data-lineage-stage]')) return;
    const stage = Number(e.target.dataset.lineageStage);
    e.currentTarget.querySelectorAll('[data-lineage-stage]').forEach(select => {
      if (Number(select.dataset.lineageStage) > stage) select.disabled = true;
    });
  }, true);
  const clamp = root => root.querySelectorAll('.lp-table td').forEach(td => {
    if (td.children.length || td.textContent.length < 160) return;
    const text = document.createElement('div'), btn = document.createElement('button');
    text.className = 'clamp'; text.textContent = td.textContent;
    btn.type = 'button'; btn.className = 'more'; btn.textContent = 'Read More';
    btn.onclick = () => { btn.textContent = text.classList.toggle('clamp') ? 'Read More' : 'Show Less'; };
    td.replaceChildren(text, btn);
  });
  clamp(document);
  document.querySelectorAll('.lp-table th').forEach(th => {
    const grip = document.createElement('span'); grip.className = 'col-grip';
    grip.title = 'Drag to resize, double-click to auto-fit'; th.appendChild(grip);
    const cells = () => [th, ...[...th.closest('table').tBodies[0].rows].map(r => r.cells[th.cellIndex]).filter(Boolean)];
    const set = w => cells().forEach(c => { c.style.width = c.style.minWidth = c.style.maxWidth = w; });
    grip.onpointerdown = e => {
      const x = e.clientX, w = th.offsetWidth; grip.setPointerCapture(e.pointerId);
      grip.onpointermove = m => set(Math.max(70, w + m.clientX - x) + 'px');
      grip.onpointerup = () => { grip.onpointermove = null; };
    };
    grip.ondblclick = () => {
      const ctx = document.createElement('canvas').getContext('2d'); ctx.font = getComputedStyle(th).font;
      set(Math.min(420, Math.max(90, ...cells().map(c => ctx.measureText(c.textContent.trim()).width + 30))) + 'px');
    };
  });
})();
