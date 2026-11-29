import { api, downloadFile } from './api.js';
import { t } from './i18n.js';
import { enhanceDialog, field, fill, h, icon, saveBlob, toast } from './ui.js';

// What this browser remembers about labels: the template and the place on the sheet where the next label goes. It is one choice, for the label of a single order
// (the order's own screen) and for a batch (the overview), because both print on the same sheet of sticker paper that is used up label by label.
export function loadLabelChoice() {
  let kept = {};
  try { kept = JSON.parse(localStorage.getItem('pp-label') || '{}') || {}; } catch { /* private mode: nothing is remembered */ }
  return { template: String(kept.template || ''), slot: Number(kept.slot) || 1 };
}

export function rememberLabelChoice(choice) {
  try { localStorage.setItem('pp-label', JSON.stringify(choice)); } catch { /* not kept */ }
}

/** The places of the sheet of a template, with the names the server gives them (`/api/labels/options`). */
export const slotsOf = (options, template) => options.formats.find((f) => f.id === template.format)?.slots || [{ id: 1, name: '1' }];

/** The place that is `count` places further on than `slot`, going round: the next free place on the sheet once `count` labels have been made. */
export const placeAfter = (slots, slot, count) => slots[(Math.max(slots.findIndex((s) => s.id === slot), 0) + count) % slots.length].id;

/**
 * The labels of these orders (rows of the overview of orders), in one PDF. The person picks the template (every label that is made from an order is made by
 * it, so they all look alike) and the place on the sheet where the first one goes, sees the orders with the sheet and place each gets, and sees the sheets as
 * they will be printed: the server makes the preview from the very PDF it then hands out, so what is shown is what is printed. An order that has a label of
 * the carrier gets that one, and the list says so (the server decides: `kind` of each place). A long batch is shown in parts. An order can be taken out here. `ctx.prefs.label_templates` is read when it is needed, never copied. Resolves true when the PDF was made.
 */
export function labelsDialog(rows, ctx) {
  return new Promise((resolve) => {
    let done = false;
    let orders = rows.slice();
    let options = null;                                              // names of sheets and places, from the server
    let sheets = 0;                                                  // how many sheets the batch makes (said by the server with every part of the preview)
    let pictures = [];                                               // the sheets that are in view, as data addresses
    let places = new Map();                                          // order id -> { sheet, slot }, as the server planned it
    let ticket = 0;                                                  // the latest preview that was asked for: an answer to an older question is dropped
    const choice = loadLabelChoice();
    const templates = () => ctx.prefs.label_templates || [];

    const body = h('div', { class: 'stack' });
    const dialog = enhanceDialog(h('dialog', { class: 'glass sheet labels-dialog' }, body));
    const intro = h('p', { class: 'muted' }, t('orders.labels_intro', { n: orders.length }));
    const carrierNote = h('p', { class: 'hint', hidden: true });                 // says how many orders get the label of their carrier, when there are any
    const failure = h('p', { class: 'error', role: 'alert', hidden: true });
    const controls = h('div', { class: 'labels-controls' });
    const list = h('ol', { class: 'labels-orders' });
    const preview = h('div', { class: 'labels-preview', 'aria-live': 'polite' });
    const more = h('button', { class: 'btn', type: 'button', hidden: true, onclick: () => ask(pictures.length) });
    const make = h('button', { class: 'btn primary', type: 'button', id: 'labels-make', onclick: makeLabels }, icon('printer'), h('span', {}, t('orders.labels_make')));

    const titleOf = (o) => o.subject || t('orders.number', { n: o.number });
    const request = () => ({ order_ids: orders.map((o) => o.id), template: choice.template, slot: choice.slot });
    const template = () => templates().find((x) => x.id === choice.template) || templates()[0];

    function drawControls() {
      const current = template();
      choice.template = current.id;
      const slots = slotsOf(options, current);
      if (!slots.some((s) => s.id === choice.slot)) choice.slot = slots[0].id;
      fill(controls,
        field(t('orders.label_template'), h('select', { onchange: (e) => { choice.template = e.target.value; rememberLabelChoice(choice); drawControls(); ask(0); } },
          templates().map((x) => h('option', { value: x.id, selected: x.id === current.id }, x.name)))),
        slots.length > 1 ? field(t('orders.label_slot'), h('select', { onchange: (e) => { choice.slot = Number(e.target.value); rememberLabelChoice(choice); ask(0); } },
          slots.map((s) => h('option', { value: String(s.id), selected: s.id === choice.slot }, s.name))), t('orders.labels_slot_hint')) : null);
    }

    // The orders as they will be printed, each with the sheet and place the server planned for it (one rule, in `labels.plan`, not worked out again here).
    function drawOrders() {
      const slots = options ? slotsOf(options, template()) : [];
      fill(list, orders.map((o) => {
        const place = places.get(String(o.id));
        const slot = place ? slots.find((s) => s.id === place.slot) : null;
        return h('li', { class: 'labels-order' },
          h('div', { class: 'labels-order-text' },
            h('strong', {}, titleOf(o)),
            h('span', { class: 'muted' }, [o.customer_name, o.subject ? t('orders.number', { n: o.number }) : null, o.city].filter(Boolean).join(' · ')),
            place ? h('span', { class: 'labels-order-place' }, t('orders.labels_place', { sheet: place.sheet, slot: slot ? slot.name : place.slot })) : null,
            place?.kind === 'carrier' ? h('span', { class: 'badge labels-order-kind' }, t('orders.labels_carrier')) : null),
          h('button', { class: 'btn small icon-only', type: 'button', title: t('orders.labels_remove', { name: titleOf(o) }), 'aria-label': t('orders.labels_remove', { name: titleOf(o) }),
            disabled: orders.length === 1, onclick: () => remove(o) }, icon('close')));
      }));
      make.disabled = !orders.length || !options;
      const carriers = [...places.values()].filter((p) => p.kind === 'carrier').length;
      carrierNote.hidden = !carriers;
      carrierNote.textContent = carriers ? t('orders.labels_carrier_hint', { n: carriers }) : '';
    }

    function remove(order) {
      orders = orders.filter((x) => x.id !== order.id);
      intro.textContent = t('orders.labels_intro', { n: orders.length });
      drawOrders();
      ask(0);
    }

    function drawPreview() {
      fill(preview, pictures.map((src, i) => h('figure', { class: 'labels-sheet' },
        h('img', { src, alt: t('orders.labels_sheet_alt', { n: i + 1, total: sheets }) }),
        h('figcaption', { class: 'hint' }, t('orders.labels_sheet', { n: i + 1, total: sheets })))));
      const left = sheets - pictures.length;
      more.hidden = left <= 0;
      more.replaceChildren(h('span', {}, t('orders.labels_more', { n: left })));
    }

    // Asks the server for the sheets from number `offset` on (0 = from the start: what the person picked has changed). The pictures that are there stay in view
    // until the new ones come, so the page does not jump.
    async function ask(offset) {
      const mine = ++ticket;
      failure.hidden = true;
      more.disabled = true;
      preview.setAttribute('aria-busy', 'true');
      try {
        const answer = await api('POST', '/api/orders/labels/preview', { ...request(), offset });
        if (mine !== ticket) return;
        pictures = (offset ? pictures : []).concat(answer.pages.map((png) => `data:image/png;base64,${png}`));
        sheets = answer.sheets;
        places = new Map(answer.places.map((p) => [p.order_id, p]));
      } catch (e) {
        if (mine !== ticket) return;
        failure.textContent = e.message;
        failure.hidden = false;
        if (!offset) { pictures = []; sheets = 0; places = new Map(); }        // what is in view is for another choice than the one that failed: never leave it standing
      }
      preview.removeAttribute('aria-busy');
      more.disabled = false;
      drawOrders();
      drawPreview();
    }

    async function makeLabels() {
      make.disabled = true;
      failure.hidden = true;
      try {
        const { blob, name } = await downloadFile('/api/orders/labels', { method: 'POST', body: request() });
        saveBlob(blob, name);
        toast(t('orders.labels_made', { n: orders.length, name }));
        choice.slot = placeAfter(slotsOf(options, template()), choice.slot, orders.length);       // the next free place on the sheet, so a half-used sheet is used up
        rememberLabelChoice(choice);
        done = true;
        dialog.close();
      } catch (e) {
        failure.textContent = e.message;
        failure.hidden = false;
        make.disabled = false;
      }
    }

    const cancel = h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.cancel'));
    if (!templates().length) {
      body.replaceChildren(h('h2', {}, t('orders.labels_title')), h('p', { class: 'muted' }, t('orders.label_none')),
        h('div', { class: 'row end' }, cancel, h('a', { class: 'btn primary', href: '#/instellingen/labels', onclick: () => dialog.close() }, t('orders.label_settings'))));
    } else {
      body.replaceChildren(h('h2', {}, t('orders.labels_title')), intro, controls, carrierNote, failure,
        h('div', { class: 'labels-columns' },
          h('section', { class: 'labels-column' }, h('h3', {}, t('orders.labels_orders')), list),
          h('section', { class: 'labels-column wide' }, h('h3', {}, t('orders.labels_preview')), preview, h('div', { class: 'row' }, more))),
        h('div', { class: 'row end' }, cancel, make));
      make.disabled = true;
      api('GET', '/api/labels/options').then((found) => { options = found; drawControls(); drawOrders(); ask(0); })
        .catch((e) => { failure.textContent = e.message; failure.hidden = false; });
    }

    dialog.addEventListener('close', () => { ticket += 1; dialog.remove(); resolve(done); });
    document.body.append(dialog);
    dialog.showModal();
  });
}
