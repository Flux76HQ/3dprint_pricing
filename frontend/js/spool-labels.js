import { api, downloadFile } from './api.js';
import { t } from './i18n.js';
import { connectionBadge, enhanceDialog, field, fill, foldHead, h, icon, saveBlob, spoolName, toast } from './ui.js';

// Labels of the rolls you picked on Filament -> Rolls, drawn from the designs made in Spoolman and printed on the label printer (`/api/spool-labels`).
// The designs are imported from Spoolman once (an administrator) and kept here; which design was used last is remembered in this browser. Only a roll that is
// Spoolman's (it has a `spoolman_id`) can have a Spoolman label: the QR code names that spool.

const KEY = 'pp-spool-label';

const remembered = () => { try { return JSON.parse(localStorage.getItem(KEY) || '{}') || {}; } catch { return {}; } };
const remember = (design, copies) => { try { localStorage.setItem(KEY, JSON.stringify({ design, copies })); } catch { /* private mode: not kept */ } };

/** The size of a design as text: 55 × 25 mm. */
const sizeOf = (d) => `${d.w} × ${d.h} mm`;

/**
 * Opens the dialog for `rolls` (the rows picked on the page). Resolves true when labels were printed or downloaded, so the selection can be cleared.
 */
export function spoolLabelDialog(rolls) {
  return new Promise((resolve) => {
    const usable = rolls.filter((r) => r.spoolman_id != null);
    const skipped = rolls.length - usable.length;
    const body = h('div', { class: 'stack' });
    const dialog = enhanceDialog(h('dialog', { class: 'glass sheet' }, body));
    const state = { options: null, design: remembered().design || '', copies: Math.max(1, Number(remembered().copies) || 1), busy: false, done: false, failure: '' };

    const designs = () => state.options?.designs || [];
    const chosen = () => designs().find((d) => d.id === state.design) || designs()[0];
    const labels = () => usable.length * state.copies;
    const tooMany = () => state.options && labels() > state.options.max_batch;

    const failure = h('p', { class: 'error', role: 'alert', hidden: true });
    const showFailure = (message) => { failure.textContent = message; failure.hidden = !message; };

    async function importDesigns() {
      state.busy = true; draw();
      try {
        const answer = await api('POST', '/api/spool-labels/designs/import', {});
        state.options = { ...state.options, designs: answer.designs };
        toast(answer.left_out ? t('spool_label.imported_left_out', { n: answer.imported, left: answer.left_out }) : t('spool_label.imported', { n: answer.imported }));
        showFailure('');
      } catch (e) { showFailure(e.message); }
      state.busy = false; draw();
    }

    async function send(printing) {
      state.busy = true; showFailure(''); draw();
      const payload = { design: chosen().id, spools: usable.map((r) => r.spoolman_id), copies: state.copies };
      try {
        remember(chosen().id, state.copies);
        if (printing) {
          const { count } = await api('POST', '/api/spool-labels/print', payload);
          toast(t('spool_label.printed', { n: count }));
        } else {
          const { blob, name, headers } = await downloadFile('/api/spool-labels/make', { method: 'POST', body: payload });
          saveBlob(blob, name);
          toast(t('spool_label.downloaded', { n: Number(headers.get('X-Label-Count')) || labels() }));
        }
        state.done = true;
        dialog.close();
      } catch (e) {
        state.busy = false; draw();
        showFailure(e.message);
      }
    }

    function draw() {
      const title = h('h2', {}, t('spool_label.title', { n: rolls.length }));
      if (!state.options) { fill(body, title, h('p', { class: 'muted' }, t('common.loading')), failure); return; }
      if (!usable.length) {
        fill(body, title, h('p', { class: 'notice warn' }, t('spool_label.none_usable')),
          h('div', { class: 'row end' }, h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.close'))));
        return;
      }
      if (!state.options.spoolman) {
        fill(body, title, h('p', { class: 'notice warn' }, t('spool_label.no_spoolman')),
          h('div', { class: 'row end' }, h('a', { class: 'btn', href: '#/instellingen', onclick: () => dialog.close() }, t('spool_label.settings')),
            h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.close'))));
        return;
      }
      const importButton = state.options.can_import
        ? h('button', { class: 'btn small', type: 'button', disabled: state.busy, onclick: importDesigns }, icon('sync'), h('span', {}, designs().length ? t('spool_label.reimport') : t('spool_label.import'))) : null;
      if (!designs().length) {
        fill(body, title, h('p', { class: 'muted' }, state.options.can_import ? t('spool_label.no_designs') : t('spool_label.no_designs_ask')),
          h('div', { class: 'row' }, importButton), failure,
          h('div', { class: 'row end' }, h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.close'))));
        return;
      }
      const design = chosen();
      state.design = design.id;
      const filament = design.kind === 'filament';
      const names = usable.slice(0, 8).map((r) => spoolName(r, ' · ')).join(', ') + (usable.length > 8 ? ` +${usable.length - 8}` : '');
      const make = h('button', { class: 'btn primary', type: 'button', id: 'spool-label-print', disabled: state.busy || tooMany() || !state.options.can_print,
        title: state.options.can_print ? '' : t('spool_label.no_printer'), onclick: () => send(true) }, icon('printer'), h('span', {}, t('spool_label.print', { n: labels() })));
      fill(body, title,
        h('p', { class: 'muted' }, t('spool_label.hint')),
        h('p', { class: 'muted spool-label-names' }, names),
        skipped ? h('p', { class: 'notice warn' }, t('spool_label.skipped', { n: skipped })) : null,
        field(t('spool_label.design'), h('select', { name: 'design', onchange: (e) => { state.design = e.target.value; draw(); } },
          designs().map((d) => h('option', { value: d.id, selected: d.id === design.id }, `${d.name} · ${sizeOf(d)} · ${t(d.kind === 'filament' ? 'spool_label.kind_filament' : 'spool_label.kind_spool')}`))),
          filament ? t('spool_label.filament_hint') : null),
        field(t('spool_label.copies'), h('input', { name: 'copies', type: 'text', inputmode: 'numeric', autocomplete: 'off', value: String(state.copies),
          onchange: (e) => { state.copies = Math.min(Math.max(1, Math.round(Number(e.target.value)) || 1), state.options.max_copies); draw(); } }),
          t('spool_label.copies_hint', { max: state.options.max_copies })),
        h('p', { role: 'status', class: tooMany() ? 'error' : '' }, tooMany() ? t('spool_label.too_many', { n: labels(), max: state.options.max_batch })
          : t(filament ? 'spool_label.summary_filament' : 'spool_label.summary', { n: labels() })),
        state.options.can_print ? null : h('p', { class: 'notice warn' }, t('spool_label.no_printer')),
        failure,
        h('div', { class: 'row' }, importButton),
        h('div', { class: 'row end' },
          h('button', { class: 'btn', type: 'button', onclick: () => dialog.requestClose() }, t('common.cancel')),
          h('button', { class: 'btn', type: 'button', disabled: state.busy || tooMany(), onclick: () => send(false) }, icon('download'), h('span', {}, t('spool_label.download'))),
          make));
    }

    dialog.addEventListener('close', () => { dialog.remove(); resolve(state.done); });
    document.body.append(dialog);
    dialog.showModal();
    draw();
    api('GET', '/api/spool-labels/options').then((found) => { state.options = found; draw(); }).catch((e) => { state.options = { designs: [], spoolman: true, can_import: false, can_print: false, max_batch: 0, max_copies: 1 }; draw(); showFailure(e.message); });
  });
}

/** The card of Settings -> Integrations for the label printer: the address of its print queue (an administrator types it, unless .env sets it), a test, and in the heading
 * whether the queue answers. Hidden for anybody but an administrator. */
export function labelPrinterCard() {
  const card = h('div', { class: 'glass card stack', hidden: true });
  const badge = connectionBadge();

  async function draw() {
    let status;
    try { status = await api('GET', '/api/spool-labels/printer'); } catch { return; }       // a convenience: the page works without it
    if (!status.can_edit) { card.hidden = true; return; }
    const problem = h('p', { class: 'notice error', role: 'alert', hidden: true });
    if (!status.configured) badge.set('off');
    else {
      badge.set('checking');
      api('GET', '/api/spool-labels/printer/connection').then((c) => {
        badge.set(c.state, { detail: c.state === 'active' ? status.host : null, message: c.why });
        problem.textContent = c.state === 'offline' ? t('spool_label.printer_offline', { why: c.why }) : '';
        problem.hidden = c.state !== 'offline';
      }).catch(() => badge.set('offline'));
    }
    const input = h('input', { type: 'text', inputmode: 'url', autocomplete: 'off', spellcheck: 'false', placeholder: 'http://192.168.1.50:631/printers/DYMO',
      value: status.url || '', disabled: status.from_env });
    const save = async () => {
      try {
        await api('PUT', '/api/spool-labels/printer', { url: input.value });
        toast(t('spool_label.printer_saved'));
      } catch (err) { toast(err.message, 'error'); }
      draw();
    };
    const test = async () => {
      try { await api('POST', '/api/spool-labels/printer/test'); toast(t('spool_label.printer_test_ok')); } catch (err) { toast(err.message, 'error'); }
    };
    fill(card, foldHead('label-printer', t('spool_label.printer_title'), { open: false, extra: badge.el }), h('p', { class: 'muted' }, t('spool_label.printer_intro')), problem,
      field(t('spool_label.printer_address'), input, status.from_env ? t('spool_label.printer_address_env') : t('spool_label.printer_address_hint')),
      h('div', { class: 'row' },
        status.from_env ? null : h('button', { class: 'btn primary', type: 'button', onclick: save }, t('common.save')),
        status.configured ? h('button', { class: 'btn', type: 'button', onclick: test }, t('spool_label.printer_test')) : null));
    card.hidden = false;
  }
  draw();
  return card;
}
