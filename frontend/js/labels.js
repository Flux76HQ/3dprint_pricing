import { api, downloadFile } from './api.js';
import { t } from './i18n.js';
import { enhanceDialog, field, fill, h, icon, saveBlob, toast } from './ui.js';

// What is shared by the places that make labels (an order's own *Label* card and the list of orders): which template and which place on the sheet the person
// used last, remembered in this browser, and the names of the sheets and their places, which come from the server (`/api/labels/options`).

const KEY = 'pp-label';

/** The remembered choice: { template, slot }. A fresh object every time, so nobody changes what somebody else holds. */
export function readLabelChoice() {
  let kept = {};
  try { kept = JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch { /* private mode: nothing is remembered */ }
  return { template: String(kept.template || ''), slot: Number(kept.slot) || 1 };
}

export function rememberLabelChoice(choice) {
  try { localStorage.setItem(KEY, JSON.stringify({ template: choice.template, slot: choice.slot })); } catch { /* not kept */ }
}

/** The places on the sheet of this template, as the server names them ({ id, name } in order); one nameless place when the sheet is not known (any more). */
export const slotsOfTemplate = (options, template) => options.formats.find((f) => f.id === template.format)?.slots || [{ id: 1, name: '1' }];

/** The place that comes after `count` labels made from `slot`: where the next label of a half-used sheet goes (the same rule as `labels.next_slot` on the server). */
export const placeAfter = (slots, slot, count) => slots[(Math.max(slots.findIndex((s) => s.id === slot), 0) + count) % slots.length].id;

/** The pages a batch takes: the first sheet is used from `slot` on, so a half-used sheet counts for what is left of it. */
export const pagesFor = (slots, slot, count) => (count ? Math.ceil((Math.max(slots.findIndex((s) => s.id === slot), 0) + count) / slots.length) : 0);

/**
 * The labels of the orders you pick, in one PDF (Orders -> *Print labels*). Pick the template (the place on the first sheet starts at 1, whatever the last label left behind, and can be changed); the stages say which orders
 * are on the list (the open ones to begin with) and every order on it has a tick of its own, and a second one for the carrier's label (PostNL) when the order
 * has one. Ticked ones get a place on the sheet each, one after the other, and a new sheet starts when it is full. An order that has a carrier's label starts
 * with that one ticked and its own label not: the carrier's label is the one that goes on the parcel. `orders` is what the list shows (`id`, `number`,
 * `customer_name`, `subject`, `status`, `has_carrier_label`), `statuses` is [[id, name]] for every stage, `open` the ids of the stages that are on the list
 * to begin with, and `templates` the label templates of the business. Resolves when the dialog is closed.
 */
export function bulkLabelDialog({ orders, statuses, open, templates }) {
  return new Promise((resolve) => {
    const body = h('div', { class: 'stack' });
    const dialog = enhanceDialog(h('dialog', { class: 'glass sheet' }, body));
    const choice = { ...readLabelChoice(), slot: 1 };                         // a batch always starts at the first place of a sheet; the remembered place is for single labels
    const sorted = [...orders].sort((a, b) => Number(a.number) - Number(b.number));
    const listed = new Set(open);                                            // the stages whose orders are on the list
    const ticked = new Set();                                                // `<id>:own` / `<id>:carrier` of what is ticked; kept while the order is on the list
    const failure = h('p', { class: 'error', role: 'alert', hidden: true });
    const summary = h('p', { role: 'status' });
    const make = h('button', { class: 'btn primary', type: 'button', id: 'bulk-make' }, icon('printer'), h('span', {}, t('orders.labels_open_make')));
    let options = null;
    let busy = false;
    let slots = [];
    let template = null;

    const onList = () => sorted.filter((o) => listed.has(o.status));
    const defaults = (o) => (o.has_carrier_label ? [`${o.id}:carrier`] : [`${o.id}:own`]);
    const picks = () => onList().flatMap((o) => [`${o.id}:own`, `${o.id}:carrier`].filter((key) => ticked.has(key)));     // in the order they are printed
    for (const o of onList()) defaults(o).forEach((key) => ticked.add(key));

    function refresh() {
      const count = picks().length;
      const tooMany = options && count > options.max_batch;
      summary.className = tooMany ? 'error' : '';
      summary.textContent = tooMany ? t('orders.labels_open_too_many', { n: count, max: options.max_batch })
        : count ? t('orders.labels_open_summary', { n: count, pages: pagesFor(slots, choice.slot, count) }) : t('orders.labels_open_none');
      make.disabled = !count || tooMany || busy;
    }

    function orderRow(o) {
      const box = (kind, text, cls = '') => h('label', { class: `check ${cls}` },
        h('input', { type: 'checkbox', checked: ticked.has(`${o.id}:${kind}`), 'data-order': o.id, 'data-kind': kind,
          onchange: (e) => { const key = `${o.id}:${kind}`; if (e.target.checked) ticked.add(key); else ticked.delete(key); refresh(); } }),
        h('span', {}, text));
      return h('li', { class: 'label-pick' },
        box('own', [`#${o.number}`, o.customer_name, o.subject].filter(Boolean).join(' · ')),
        o.has_carrier_label ? box('carrier', t('orders.labels_open_carrier'), 'carrier') : null);
    }

    function draw() {
      if (!templates.length) {
        fill(body, h('h2', {}, t('orders.labels_open_title')), h('p', { class: 'muted' }, t('orders.label_none')),
          h('div', { class: 'row end' }, h('a', { class: 'btn', href: '#/instellingen/labels', onclick: () => dialog.close() }, t('orders.label_settings'))));
        return;
      }
      if (!options) { fill(body, h('h2', {}, t('orders.labels_open_title')), h('p', { class: 'muted' }, t('common.loading'))); return; }
      template = templates.find((x) => x.id === choice.template) || templates[0];
      choice.template = template.id;
      slots = slotsOfTemplate(options, template);
      if (!slots.some((s) => s.id === choice.slot)) choice.slot = slots[0].id;
      const rows = onList();
      const setAll = (on) => { for (const o of rows) for (const kind of ['own', 'carrier']) { const key = `${o.id}:${kind}`; if (on && (kind === 'own' || o.has_carrier_label)) ticked.add(key); else ticked.delete(key); } draw(); };
      fill(body,
        h('h2', {}, t('orders.labels_open_title')),
        h('p', { class: 'muted' }, t('orders.labels_open_hint')),
        field(t('orders.label_template'), h('select', { name: 'template', onchange: (e) => { choice.template = e.target.value; rememberLabelChoice(choice); draw(); } },
          templates.map((x) => h('option', { value: x.id, selected: x.id === template.id }, x.name)))),
        slots.length > 1 ? field(t('orders.label_slot'), h('select', { name: 'slot', onchange: (e) => { choice.slot = Number(e.target.value); rememberLabelChoice(choice); refresh(); } },
          slots.map((s) => h('option', { value: String(s.id), selected: s.id === choice.slot }, s.name))), t('orders.labels_open_slot_hint')) : null,
        h('fieldset', { class: 'stack' }, h('legend', {}, t('orders.labels_open_statuses')),
          statuses.map(([id, name]) => h('label', { class: 'check' },
            h('input', { type: 'checkbox', name: 'status', value: id, checked: listed.has(id),
              onchange: (e) => {
                const mine = sorted.filter((o) => o.status === id);
                if (e.target.checked) { listed.add(id); mine.forEach((o) => defaults(o).forEach((key) => ticked.add(key))); } else listed.delete(id);
                draw();
              } }),
            h('span', {}, `${name} (${sorted.filter((o) => o.status === id).length})`)))),
        h('div', { class: 'row' },
          h('button', { class: 'btn tool', type: 'button', disabled: !rows.length, onclick: () => setAll(true) }, t('list.select_all')),
          h('button', { class: 'btn tool', type: 'button', disabled: !rows.length, onclick: () => setAll(false) }, t('list.select_none'))),
        rows.length ? h('ul', { class: 'label-picks' }, rows.map(orderRow)) : h('p', { class: 'muted' }, t('orders.labels_open_empty')),
        summary, failure,
        h('div', { class: 'row end' }, h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.cancel')), make));
      refresh();
    }

    make.addEventListener('click', async () => {
      busy = true; failure.hidden = true; refresh();
      try {
        const items = picks().map((key) => { const [order_id, kind] = key.split(':'); return { order_id, kind }; });
        const { blob, name, headers } = await downloadFile('/api/orders/labels', { method: 'POST', body: { template: template.id, slot: choice.slot, items } });
        const made = Number(headers.get('X-Label-Count')) || 0;
        saveBlob(blob, name);
        toast(t('orders.label_made', { name }));
        choice.slot = placeAfter(slots, choice.slot, made);                          // the sheet goes on where this one ended, for the next label of any kind
        rememberLabelChoice(choice);
        dialog.close();
      } catch (e) {
        busy = false; refresh();
        failure.textContent = e.message; failure.hidden = false;
      }
    });

    dialog.addEventListener('close', () => { dialog.remove(); resolve(); });
    document.body.append(dialog);
    dialog.showModal();
    draw();
    if (templates.length) api('GET', '/api/labels/options').then((found) => { options = found; draw(); }).catch((e) => { failure.textContent = e.message; failure.hidden = false; draw(); });
  });
}
