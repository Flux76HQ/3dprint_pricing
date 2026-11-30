import { api } from './api.js';
import { formatDateTime, t } from './i18n.js';
import { confirmDialog, connectionBadge, field, fill, foldHead, h, icon, toast } from './ui.js';

/** Read every spool of Spoolman; says what came of it. True when it went through. */
async function runSync() {
  try {
    toast(t('spoolman.done', await api('POST', '/api/spoolman/sync')));
    return true;
  } catch (err) { toast(err.message, 'error'); return false; }
}

/** The slim version for the Filament page, one line next to the Stock / Rolls tabs: when Spoolman was last read and a Sync button. The
 * address, the library and the rolls going to Spoolman are in Settings. Hidden while there is no Spoolman. */
export function spoolmanBar(onSynced = () => {}) {
  const bar = h('div', { class: 'spoolman-bar', hidden: true });
  async function draw() {
    let status;
    try { status = await api('GET', '/api/spoolman'); } catch { return; }          // a convenience: the page works without it
    if (!status.enabled) { bar.hidden = true; return; }
    const when = status.last_sync ? formatDateTime(status.last_sync, { dateStyle: 'short', timeStyle: 'short' }) : t('spoolman.never');
    fill(bar, h('span', { class: 'muted' }, t('spoolman.bar', { when })),
      status.pending ? h('span', { class: 'badge', title: t('spoolman.pending', { n: status.pending }) }, t('spoolman.pending_short', { n: status.pending })) : null,
      status.can_sync ? h('button', { class: 'btn small', type: 'button', onclick: async (e) => {
        const button = e.currentTarget;
        button.disabled = true;
        if (await runSync()) onSynced();
        draw();
      } }, icon('sync'), h('span', {}, t('spoolman.sync_short'))) : null);
    bar.hidden = false;
  }
  draw();
  return bar;
}

/** The Spoolman card: where the rolls come from, when they were last read, and the Sync button. It stays hidden while there is no Spoolman,
 * so an installation without one looks as before; with `configure` (Settings) an administrator sees it anyway, with the field for the address.
 * `onSynced` runs after a sync that went through (to redraw a list). */
export function spoolmanCard(onSynced = () => {}, { configure = false } = {}) {
  const card = h('div', { class: 'glass card stack', hidden: true });
  const badge = connectionBadge();                                 // in the heading, so it can be read while the card is folded

  async function draw() {
    let status;
    try { status = await api('GET', '/api/spoolman'); } catch { return; }          // a convenience: the page works without it
    const setup = configure && status.can_sync;
    if (!status.enabled && !setup) { card.hidden = true; return; }
    // Not configured, or asked whether Spoolman answers (which can take a moment: the heading says "checking" until it does); why not, when it does not, is shown in the card.
    const problem = h('p', { class: 'notice error', role: 'alert', hidden: true });
    if (!status.enabled) badge.set('off');
    else {
      badge.set('checking');
      api('GET', '/api/spoolman/connection').then((c) => {
        badge.set(c.state, { detail: c.state === 'active' ? status.host : null, message: c.message });
        problem.textContent = c.message || '';
        problem.hidden = !c.message;
      }).catch(() => badge.set('offline'));
    }
    // The address: typed here by an administrator, unless .env sets it (then it is shown and cannot be changed).
    const input = h('input', { type: 'text', inputmode: 'url', autocomplete: 'off', spellcheck: 'false', placeholder: 'http://spoolman:8000',
      value: status.url || '', disabled: status.from_env });
    const save = async () => {
      try {
        await api('PUT', '/api/spoolman/settings', { url: input.value });
        toast(t('spoolman.saved'));
      } catch (err) { toast(err.message, 'error'); }
      draw();
    };
    const test = async () => {
      try { await api('POST', '/api/spoolman/test'); toast(t('spoolman.test_ok')); } catch (err) { toast(err.message, 'error'); }
    };
    const address = !setup ? null : h('div', { class: 'stack' },
      field(t('spoolman.address'), input, status.from_env ? t('spoolman.address_env') : t('spoolman.address_hint')),
      h('div', { class: 'row' },
        status.from_env ? null : h('button', { class: 'btn primary', type: 'button', onclick: save }, t('common.save')),
        status.enabled ? h('button', { class: 'btn', type: 'button', onclick: test }, t('spoolman.test')) : null));
    if (!status.enabled) {
      fill(card, foldHead('spoolman', t('spoolman.title'), { open: false, extra: badge.el }), h('p', { class: 'muted' }, t('spoolman.setup_intro')), address);
      card.hidden = false;
      return;
    }
    const sync = h('button', { class: 'btn primary', type: 'button', onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      if (await runSync()) onSynced();
      button.disabled = false;
      draw();
    } }, icon('sync'), h('span', {}, t('spoolman.sync')));
    // The filaments of the library go to Spoolman: asked first, with the numbers, like the other syncs.
    // What is left over after a run of it: more to do than one run does, a field Spoolman lacks for the Bambu Lab ID (`bambulab_id`, on the filament and on the spool),
    // and the Bambu Lab filaments the library knows no ID for.
    const pushRest = (run) => [run.left ? t('spoolman.push_left', run) : null,
      run.no_field?.length ? t('spoolman.field_missing', { where: run.no_field.join(' / ') }) : null,
      run.without ? t('spoolman.push_without', run) : null].filter(Boolean).join(' ');
    const push = async () => {
      try {
        const plan = await api('POST', '/api/spoolman/push-library?dry_run=1');
        const ids = plan.completed || plan.spools;                    // existing filaments and spools that get their Bambu Lab ID
        if (!plan.created && !ids) { toast([t('spoolman.push_nothing'), pushRest(plan)].filter(Boolean).join(' ')); return; }
        const ask = [plan.created ? t('spoolman.push_confirm', plan) : null, ids ? t('spoolman.push_ids', plan) : null, pushRest(plan)].filter(Boolean).join(' ');
        if (!(await confirmDialog(ask, plan.created ? t('spoolman.push_do') : t('spoolman.push_ids_do')))) return;
        const done = await api('POST', '/api/spoolman/push-library');
        toast([done.created ? t('spoolman.push_done', done) : null, done.completed || done.spools ? t('spoolman.push_ids_done', done) : null, pushRest(done)]
          .filter(Boolean).join(' '));
      } catch (err) { toast(err.message, 'error'); }
    };
    // Filaments that are the same but have another name (Geel and Yellow) get one name, the English one: Spoolman's filaments, the rolls here and the library. Nothing is
    // deleted in Spoolman. The list of what changes is shown first, as the dry run of the server made it, and what is confirmed is exactly what is done.
    const mergeNames = async () => {
      try {
        const plan = await api('POST', '/api/spoolman/merge-names?dry_run=1');
        const count = (run) => ({ spoolman: run.spoolman.renamed, filaments: run.spoolman.merged, spools: run.spoolman.moved, rolls: run.rolls.renamed,
          library: run.library.renamed + run.library.merged, merged: run.library.merged });
        const rest = [plan.spoolman.left ? t('spoolman.push_left', { left: plan.spoolman.left }) : null,
          plan.library.skipped ? t('spoolman.merge_skipped', { n: plan.library.skipped }) : null].filter(Boolean).join(' ');
        const n = plan.spoolman.renamed + plan.spoolman.merged + plan.rolls.renamed + plan.rolls.ids + plan.library.renamed + plan.library.merged;
        if (!n) { toast([t('spoolman.merge_nothing'), rest].filter(Boolean).join(' ')); return; }
        // Deleting a duplicate filament in Spoolman cannot be undone: the question says so in words of its own, and only a run that deletes nothing says that nothing is deleted.
        const summary = [t('spoolman.merge_confirm', count(plan)), plan.spoolman.merged ? t('spoolman.merge_delete', count(plan)) : t('spoolman.merge_names_only'),
          plan.rolls.ids ? t('spoolman.merge_ids', { n: plan.rolls.ids }) : null, rest].filter(Boolean).join(' ');
        const where = { spoolman: t('spoolman.merge_in_spoolman'), rolls: t('spoolman.merge_in_rolls'), library: t('spoolman.merge_in_library') };      // not a computed key: `test_i18n` reads every one
        const joined = (c) => (!c.merged ? '' : c.where === 'spoolman'
          ? ` (${t('spoolman.merge_joined_filament')}; ${t('spoolman.merge_moves', { n: c.spools })})` : ` (${t('spoolman.merge_joined')})`);
        const list = h('ul', { class: 'merge-list' }, plan.changes.map((c) => h('li', {},
          `${where[c.where]}: ${c.of ? `${c.of} · ` : ''}${c.from} → ${c.to}${joined(c)}`)),
        plan.more ? h('li', { class: 'muted' }, t('spoolman.merge_more', { n: plan.more })) : null);
        if (!(await confirmDialog(h('div', { class: 'stack' }, h('p', {}, summary), list), t('spoolman.merge_do')))) return;
        const done = await api('POST', '/api/spoolman/merge-names');
        toast([t('spoolman.merge_done', count(done)), done.spoolman.kept ? t('spoolman.merge_kept', { n: done.spoolman.kept }) : null, rest].filter(Boolean).join(' '));
        onSynced();
      } catch (err) { toast(err.message, 'error'); }
      draw();
    };
    // The rolls typed in here become spools in Spoolman and are linked to them: asked first, with the numbers.
    const pushRolls = async () => {
      try {
        // What a run comes to: the spools it makes (`made`), the rolls Spoolman already has as a spool (only linked), and what is left for another run.
        const says = (run, made) => [run.created ? made : null, run.linked ? t('spoolman.rolls_linked', run) : null,
          run.left ? t('spoolman.push_left', run) : null].filter(Boolean).join(' ');
        const plan = await api('POST', '/api/spoolman/push-rolls?dry_run=1');
        if (!plan.created && !plan.linked) { toast([t('spoolman.rolls_nothing'), says(plan, null)].filter(Boolean).join(' ')); return; }
        const go = plan.created ? t('spoolman.rolls_do') : t('spoolman.rolls_link_do');
        if (!(await confirmDialog(says(plan, t('spoolman.rolls_confirm', plan)), go))) return;
        const done = await api('POST', '/api/spoolman/push-rolls');
        toast(says(done, t('spoolman.rolls_done', done)));
        onSynced();
      } catch (err) { toast(err.message, 'error'); }
      draw();
    };
    // The group of a roll is the location of its spool: moving a roll tells Spoolman at once, a sync reads the locations, and a group that is made, renamed or deleted here
    // is made, renamed or deleted on Spoolman's list of locations too. What is left is what was there before that: a group Spoolman has nowhere (also an empty one) goes on
    // its list, and a roll that was in a group before it was linked to its spool puts that group in Spoolman as its location, where Spoolman has none (a location it has is
    // never replaced). Asked first, with the numbers.
    const pushGroups = async () => {
      try {
        const plan = await api('POST', '/api/spoolman/push-groups?dry_run=1');
        const rest = [plan.other ? t('spoolman.groups_other', { n: plan.other }) : null, plan.left ? t('spoolman.push_left', plan) : null].filter(Boolean).join(' ');
        if (!plan.set && !plan.listed) { toast([t('spoolman.groups_nothing'), rest].filter(Boolean).join(' ')); return; }
        const ask = [plan.listed ? t('spoolman.groups_listed', { n: plan.listed }) : null, plan.set ? t('spoolman.groups_confirm', { n: plan.set }) : null, rest].filter(Boolean).join(' ');
        if (!(await confirmDialog(ask, t('spoolman.groups_do')))) return;
        const done = await api('POST', '/api/spoolman/push-groups');
        toast([done.listed ? t('spoolman.groups_listed_done', { n: done.listed }) : null, done.set ? t('spoolman.groups_done', { n: done.set }) : null, rest].filter(Boolean).join(' '));
      } catch (err) { toast(err.message, 'error'); }
      draw();
    };
    fill(card, foldHead('spoolman', t('spoolman.title'), { open: false, extra: badge.el }),
      h('p', { class: 'muted' }, t('spoolman.intro')), problem,
      h('p', { class: 'hint breakable' }, t('spoolman.status', { host: status.host, n: status.rolls,
        when: status.last_sync ? formatDateTime(status.last_sync, { dateStyle: 'short', timeStyle: 'short' }) : t('spoolman.never') })),
      status.pending ? h('p', { class: 'notice', role: 'status' }, t('spoolman.pending', { n: status.pending })) : null,
      status.can_sync ? h('div', { class: 'row' }, sync,
        h('button', { class: 'btn', type: 'button', onclick: push }, t('spoolman.push')),
        h('button', { class: 'btn', type: 'button', onclick: pushRolls }, t('spoolman.rolls')),
        h('button', { class: 'btn', type: 'button', onclick: pushGroups }, t('spoolman.groups')),
        h('button', { class: 'btn', type: 'button', onclick: mergeNames }, t('spoolman.merge'))) : h('p', { class: 'hint' }, t('spoolman.admin_only')),
      setup ? h('p', { class: 'hint' }, t('spoolman.push_hint')) : null,
      setup ? h('p', { class: 'hint' }, t('spoolman.rolls_hint')) : null,
      setup ? h('p', { class: 'hint' }, t('spoolman.groups_hint')) : null,
      setup ? h('p', { class: 'hint' }, t('spoolman.merge_hint')) : null,
      address);
    card.hidden = false;
  }
  draw();
  return card;
}
