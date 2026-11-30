import { t } from './i18n.js';
import { h } from './ui.js';

/** The list a person confirms before filaments are merged or renamed (the `changes` and `more` of the server's answer, `spoolman.merge_names` / `merge_colours`): one line per
 * change with where it happens (Spoolman, a roll, the library) and, for what becomes one, what goes with it: a filament of Spoolman that is deleted and the spools that
 * move, or a library entry that is one with another. It scrolls inside the dialog (`.merge-list`). */
export function mergeList(plan) {
  // Not a computed key: `test_i18n` reads every key the screens use.
  const where = { spoolman: t('spoolman.merge_in_spoolman'), rolls: t('spoolman.merge_in_rolls'), library: t('spoolman.merge_in_library') };
  // A filament of Spoolman that goes says what it goes into (`into`) and, when the one that stays is renamed, what that becomes.
  const joined = (c) => (!c.merged ? '' : c.where === 'spoolman'
    ? ` (${t('spoolman.merge_joined_filament')}; ${t('spoolman.merge_moves', { n: c.spools })}${c.into !== c.to ? `; ${t('spoolman.merge_becomes', { from: c.into, to: c.to })}` : ''})`
    : ` (${t('spoolman.merge_joined')})`);
  const goal = (c) => (c.where === 'spoolman' && c.merged ? c.into : c.to);
  return h('ul', { class: 'merge-list' }, plan.changes.map((c) => h('li', {}, `${where[c.where]}: ${c.of ? `${c.of} · ` : ''}${c.from} → ${goal(c)}${joined(c)}`)),
    plan.more ? h('li', { class: 'muted' }, t('spoolman.merge_more', { n: plan.more })) : null);
}
