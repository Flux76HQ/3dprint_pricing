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
 * The labels of all the open orders in one PDF (Orders -> *Labels for the open orders*). Pick the template and the place on the first sheet, say which
 * stages count (the ones that still have to be sent, to begin with) and get one PDF with a label per order, on as many sheets as it takes. `orders` is what
 * the list shows (only `status` is read), `statuses` is [[id, name]] for every stage, `open` the ids of the stages that are open, and `templates` the label
 * templates of the business. Resolves when the dialog is closed.
 */
export function bulkLabelDialog({ orders, statuses, open, templates }) {
  return new Promise((resolve) => {
    const body = h('div', { class: 'stack' });
    const dialog = enhanceDialog(h('dialog', { class: 'glass sheet' }, body));
    const choice = readLabelChoice();
    const chosen = new Set(open);
    const failure = h('p', { class: 'error', role: 'alert', hidden: true });
    let options = null;
    let busy = false;
    const countOf = (status) => orders.filter((o) => o.status === status).length;

    function draw() {
      if (!templates.length) {
        fill(body, h('h2', {}, t('orders.labels_open_title')), h('p', { class: 'muted' }, t('orders.label_none')),
          h('div', { class: 'row end' }, h('a', { class: 'btn', href: '#/instellingen/labels', onclick: () => dialog.close() }, t('orders.label_settings'))));
        return;
      }
      if (!options) { fill(body, h('h2', {}, t('orders.labels_open_title')), h('p', { class: 'muted' }, t('common.loading'))); return; }
      const template = templates.find((x) => x.id === choice.template) || templates[0];
      choice.template = template.id;
      const slots = slotsOfTemplate(options, template);
      if (!slots.some((s) => s.id === choice.slot)) choice.slot = slots[0].id;
      const count = statuses.filter(([id]) => chosen.has(id)).reduce((sum, [id]) => sum + countOf(id), 0);
      const pages = pagesFor(slots, choice.slot, count);
      const tooMany = count > options.max_batch;
      fill(body,
        h('h2', {}, t('orders.labels_open_title')),
        h('p', { class: 'muted' }, t('orders.labels_open_hint')),
        field(t('orders.label_template'), h('select', { name: 'template', onchange: (e) => { choice.template = e.target.value; rememberLabelChoice(choice); draw(); } },
          templates.map((x) => h('option', { value: x.id, selected: x.id === template.id }, x.name)))),
        slots.length > 1 ? field(t('orders.label_slot'), h('select', { name: 'slot', onchange: (e) => { choice.slot = Number(e.target.value); rememberLabelChoice(choice); draw(); } },
          slots.map((s) => h('option', { value: String(s.id), selected: s.id === choice.slot }, s.name))), t('orders.labels_open_slot_hint')) : null,
        h('fieldset', { class: 'stack' }, h('legend', {}, t('orders.labels_open_statuses')),
          statuses.map(([id, name]) => h('label', { class: 'check' },
            h('input', { type: 'checkbox', name: 'status', value: id, checked: chosen.has(id), onchange: (e) => { if (e.target.checked) chosen.add(id); else chosen.delete(id); draw(); } }),
            h('span', {}, `${name} (${countOf(id)})`)))),
        h('p', { role: 'status', id: 'bulk-summary', class: tooMany ? 'error' : '' },
          tooMany ? t('orders.labels_open_too_many', { n: count, max: options.max_batch }) : count ? t('orders.labels_open_summary', { n: count, pages }) : t('orders.labels_open_none')),
        failure,
        h('div', { class: 'row end' },
          h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.cancel')),
          h('button', { class: 'btn primary', type: 'button', id: 'bulk-make', disabled: !count || tooMany || busy, onclick: () => make(template, slots) },
            icon('printer'), h('span', {}, t('orders.labels_open_make')))));
    }

    async function make(template, slots) {
      busy = true; failure.hidden = true; draw();
      try {
        const query = `template=${encodeURIComponent(template.id)}&slot=${choice.slot}&status=${statuses.filter(([id]) => chosen.has(id)).map(([id]) => id).join(',')}`;
        const { blob, name, headers } = await downloadFile(`/api/orders/labels?${query}`);
        const made = Number(headers.get('X-Label-Count')) || 0;
        saveBlob(blob, name);
        toast(t('orders.label_made', { name }));
        choice.slot = placeAfter(slots, choice.slot, made);                          // the sheet goes on where this one ended, for the next label of any kind
        rememberLabelChoice(choice);
        dialog.close();
      } catch (e) {
        busy = false; draw();
        failure.textContent = e.message; failure.hidden = false;
      }
    }

    dialog.addEventListener('close', () => { dialog.remove(); resolve(); });
    document.body.append(dialog);
    dialog.showModal();
    draw();
    if (templates.length) api('GET', '/api/labels/options').then((found) => { options = found; draw(); }).catch((e) => { failure.textContent = e.message; failure.hidden = false; draw(); });
  });
}
