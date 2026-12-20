import { api } from './api.js';
import { formatDate, formatDateTime, t } from './i18n.js';
import { plateThumb, plateTitle } from './plate-thumb.js';
import { fill, fmt, h, icon, toast } from './ui.js';

// The print planning: every plate that still has to be printed for the orders in progress, with its print time, and a start (date and time) the person
// hangs on it, so it shows when it is done. What is listed and how long it takes is the server's (`printplan.py`); the end is only start + time.
// An entry whose time cannot be read is listed too, with a warning, and can be given a start all the same (it just has no end).

// The words per reason the server gives (`unknown`), written out so every key is found where it is used.
const WHY = {
  no_model: 'printplan.unknown.no_model', no_file: 'printplan.unknown.no_file', not_sliced: 'printplan.unknown.not_sliced', no_time: 'printplan.unknown.no_time',
};
const when = (iso) => formatDateTime(iso, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const hours = (n) => t('printplan.hours', { n: fmt(n, 2) });
/** "2026-12-21T09:30" typed as a local time, plus `h` hours, as the same kind of text (a `datetime-local` value). */
function plus(start, h) {
  const d = new Date(start);
  d.setMinutes(d.getMinutes() + Math.round(h * 60));
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function printPlanView() {
  const root = h('section', { class: 'page printplan' });
  const body = h('div', { class: 'stack' });
  let items = [];

  async function save(item, value) {
    const before = item.planned_start;
    item.planned_start = value || null;
    draw();
    try {
      await api('PUT', '/api/print-plan', { order_id: item.order_id, project_id: item.project_id, file_id: item.file_id, plate: item.plate, copy: item.copy, planned_start: value || null });
    } catch (e) {
      item.planned_start = before;
      draw();
      toast(e.message, 'error');
    }
  }

  function row(item) {
    const known = item.hours != null;
    const end = known && item.planned_start ? plus(item.planned_start, item.hours) : null;
    const input = h('input', { type: 'datetime-local', step: 300, value: item.planned_start || '', 'aria-label': t('printplan.start'),
      onchange: (e) => save(item, e.target.value) });
    const model = item.project_id ? h('span', {}, item.project_name || '—', item.quantity > 1 ? h('span', { class: 'muted' }, ` · ${t('printplan.copy_n', { n: item.copy, total: item.quantity })}`) : null) : h('span', { class: 'muted' }, '—');
    // What the plate is called in the slicer (else what stands on it), then the file and the plate number; with the slicer's picture of it, small, which a mouse over it shows larger.
    const label = plateTitle(item);
    const plate = item.filename ? h('div', { class: 'cell-sub muted' }, label ? [h('strong', {}, label), ' · '] : null, item.filename,
      item.unknown === 'not_sliced' ? null : ` · ${t('printplan.plate_n', { n: item.plate })}`) : null;
    const thumb = item.picture && item.file_id ? plateThumb(item.file_id, item.plate, [item.project_name, label || t('printplan.plate_n', { n: item.plate })].filter(Boolean).join(' · ')) : null;
    return h('tr', { class: item.unknown ? 'unknown' : '' },
      h('th', { scope: 'row' }, h('a', { href: `#/bestellingen/${item.order_id}` }, item.order_subject || t('orders.number', { n: item.order_number })),
        h('div', { class: 'cell-sub muted' }, item.customer_name, item.delivery_date ? ` · ${t('printplan.delivery', { date: formatDate(`${item.delivery_date}T12:00:00`, { day: 'numeric', month: 'short' }) })}` : '')),
      h('td', {}, h('div', { class: 'plate-cell' }, thumb, h('div', {}, model, plate))),
      h('td', { class: 'num' }, known ? hours(item.hours) : h('span', { class: 'pill warn', title: t(WHY[item.unknown]) }, '⚠ ', t(WHY[item.unknown]))),
      h('td', {}, input, item.planned_start ? h('button', { class: 'btn tool', type: 'button', title: t('printplan.clear'), 'aria-label': t('printplan.clear'), onclick: () => save(item, null) }, '×') : null),
      h('td', { class: 'num' }, end ? when(end) : '—'));
  }

  function draw() {
    if (!items.length) { fill(body, h('p', { class: 'muted' }, t('printplan.nothing'))); return; }
    // Planned ones first, by start; the rest keeps the server's order (order number).
    const sorted = [...items].sort((a, b) => (a.planned_start && b.planned_start ? a.planned_start.localeCompare(b.planned_start) : a.planned_start ? -1 : b.planned_start ? 1 : 0));
    const total = items.reduce((sum, i) => sum + (i.hours || 0), 0);
    const open = items.filter((i) => !i.planned_start).reduce((sum, i) => sum + (i.hours || 0), 0);
    const unknown = items.filter((i) => i.hours == null).length;
    fill(body,
      h('div', { class: 'glass card row' },
        h('div', {}, h('div', { class: 'muted' }, t('printplan.total')), h('strong', {}, hours(total))),
        h('div', {}, h('div', { class: 'muted' }, t('printplan.total_unplanned')), h('strong', {}, hours(open))),
        unknown ? h('span', { class: 'pill warn' }, '⚠ ', t('printplan.unknown_count', { n: unknown })) : null),
      h('div', { class: 'table-wrap glass card' }, h('table', { class: 'data-table' },
        h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('printplan.order')), h('th', { scope: 'col' }, t('printplan.model')), h('th', { scope: 'col', class: 'num' }, t('printplan.time')),
          h('th', { scope: 'col' }, t('printplan.start')), h('th', { scope: 'col', class: 'num' }, t('printplan.end')))),
        h('tbody', {}, sorted.map((i) => row(i))))));
  }

  fill(root, h('header', { class: 'page-head' }, h('div', {}, h('h1', {}, icon('calendar-clock'), t('printplan.title')))), h('p', { class: 'page-intro muted' }, t('printplan.intro')), body);
  api('GET', '/api/print-plan').then((r) => { items = r.items; draw(); }).catch((e) => toast(e.message, 'error'));
  return root;
}
