import { t } from './i18n.js';
import { fmt, h, spoolName } from './ui.js';

// The colour of a roll: its own colour code when it has one, else a guess from the name ("Black", "zwart", "Jet Black", ...), else none.
const NAMES = {
  black: '#222222', zwart: '#222222', white: '#f2f2f2', wit: '#f2f2f2', grey: '#9e9e9e', gray: '#9e9e9e', grijs: '#9e9e9e', silver: '#c0c0c0', zilver: '#c0c0c0',
  red: '#e53935', rood: '#e53935', orange: '#fb8c00', oranje: '#fb8c00', yellow: '#fdd835', geel: '#fdd835', green: '#43a047', groen: '#43a047',
  blue: '#1e88e5', blauw: '#1e88e5', purple: '#8e24aa', paars: '#8e24aa', violet: '#8e24aa', pink: '#ec407a', roze: '#ec407a', brown: '#6d4c41', bruin: '#6d4c41',
  gold: '#d4af37', goud: '#d4af37', beige: '#d7c4a3', natural: '#e8dcc2', naturel: '#e8dcc2', cream: '#f3e9cf', creme: '#f3e9cf', ivory: '#f6f0dc', ivoor: '#f6f0dc',
  transparent: '#cfe3ea', transparant: '#cfe3ea', clear: '#cfe3ea', cyan: '#00bcd4', magenta: '#d81b60', lime: '#cddc39', turquoise: '#1abc9c', teal: '#009688',
  navy: '#1a237e', marine: '#1a237e', bronze: '#a1662f', brons: '#a1662f', copper: '#b87333', koper: '#b87333', skin: '#e0b99a', huid: '#e0b99a',
};
const HEX = /^#[0-9a-f]{6}$/;

export function colourOf(item) {
  const own = String(item.colour_hex || '').toLowerCase();
  if (HEX.test(own)) return own;
  for (const word of String(item.colour || '').toLowerCase().split(/[^a-zà-ÿ]+/)) if (NAMES[word]) return NAMES[word];
  return null;
}

const NS = 'http://www.w3.org/2000/svg';
const part = (name, attrs) => { const el = document.createElementNS(NS, name); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); return el; };

/** A filament spool seen from the front, in the colour of the roll (the wound filament); a roll without a colour gets a neutral one.
    Drawn on the 24 x 24 grid of the Material Design icons (which have no filament spool of their own), with the same keylines.
    `state` says what the roll is, and without it the spool is drawn as it always was: `sealed` (not used yet: a dashed rim), `open` (the wound layer is as thick as what is left,
    `fill` being 0..1 of the roll), `ams` (open, and a ring round it: it sits in a printer) or `ghost` (ordered, not here yet: only an outline). */
export function spoolIcon(colour, size = 36, { state = null, fill = 1 } = {}) {
  const svg = part('svg', { viewBox: '0 0 24 24', width: size, height: size, class: `spool-icon${state ? ` spool-${state}` : ''}`, 'aria-hidden': 'true', focusable: 'false' });
  if (colour && HEX.test(colour)) svg.style.setProperty('--spool-colour', colour);
  const hole = (angle) => part('circle', { cx: (12 + 2.7 * Math.cos(angle)).toFixed(2), cy: (12 + 2.7 * Math.sin(angle)).toFixed(2), r: 0.95, class: 'spool-hole' });
  const used = state === 'open' || state === 'ams';
  const wound = used ? 5.2 + (8.7 - 5.2) * Math.max(0.12, Math.min(1, Number(fill) || 0)) : 8.7;           // a bare spool keeps a little: an empty roll is still a spool
  svg.append(
    part('circle', { cx: 12, cy: 12, r: 10.4, class: 'spool-flange' }),
    part('circle', { cx: 12, cy: 12, r: wound, class: 'spool-wound' }),
    part('circle', { cx: 12, cy: 12, r: Math.max(5.6, wound - 1.7), class: 'spool-turn' }),
    part('circle', { cx: 12, cy: 12, r: 5.2, class: 'spool-hub' }),
    hole(-Math.PI / 2), hole(-Math.PI / 2 + 2 * Math.PI / 3), hole(-Math.PI / 2 + 4 * Math.PI / 3));
  if (state === 'sealed') svg.append(part('circle', { cx: 12, cy: 12, r: 8.7, class: 'spool-seal' }), part('circle', { cx: 12, cy: 12, r: 8.7, class: 'spool-seal dark' }));
  if (state === 'ams') svg.append(part('circle', { cx: 12, cy: 12, r: 11.3, class: 'spool-ring' }));
  return svg;
}

// --- what a roll is: sealed, open, in a printer ------------------------------------------------------------------------------
// The server keeps no such status: a roll is sealed while nothing has been taken off it (what is left is its whole weight), open from then on, and "in a printer" when a slot
// of an AMS says so (`slotIndex` in haspelsync.js; what is in the printers is asked after the screen is open and never waited for). Nothing here is stored.

/** `sealed` or `open`. A roll that does not say what it weighs new is open: it cannot be told. */
export function rollState(roll) {
  const whole = Number(roll.roll_weight_g), left = Number(roll.remaining_g);
  return whole > 0 && left >= whole ? 'sealed' : 'open';
}
/** How much of the roll is left, 0..1. */
export const rollFill = (roll) => (Number(roll.roll_weight_g) > 0 ? Math.max(0, Math.min(1, Number(roll.remaining_g) / Number(roll.roll_weight_g))) : 1);

const ORDER = { ams: 0, open: 1, sealed: 2 };
const ROLL_WORD = { open: 'stock.roll_open', sealed: 'stock.roll_sealed' };
/** The rolls of a kind, each with what it is (`ams` when `loaded(roll)` names a slot of a printer), the ones in a printer first, then the open ones, the sealed last. */
export function rollsOf(g, loaded = () => null) {
  return (g.rolls || []).map((roll) => { const slot = loaded(roll); return { roll, slot, state: slot ? 'ams' : rollState(roll) }; })
    .sort((a, b) => ORDER[a.state] - ORDER[b.state] || Number(a.roll.remaining_g) - Number(b.roll.remaining_g));
}
/** How many rolls of a kind are in a printer, open and sealed. */
export function rollCounts(g, loaded = () => null) {
  const counts = { ams: 0, open: 0, sealed: 0 };
  for (const { state } of rollsOf(g, loaded)) counts[state] += 1;
  return counts;
}
/** "2 sealed · 1 open", with the rolls in a printer counted as open. */
export function rollSummary(g, loaded) {
  const c = rollCounts(g, loaded);
  return [c.sealed ? t('stock.state_sealed', { n: c.sealed }) : null, c.open + c.ams ? t('stock.state_open', { n: c.open + c.ams }) : null].filter(Boolean).join(' · ');
}
/** The label of what a printer holds of a kind: "AMS A1", or "AMS ×2" when more than one roll of it is in a printer; null when none is. */
export function amsLabel(g, loaded) {
  const slots = rollsOf(g, loaded).filter((r) => r.slot);
  if (!slots.length) return null;
  return slots.length === 1 ? t('stock.in_ams', { slot: slots[0].slot.label }) : t('stock.in_ams_many', { n: slots.length });
}
/** How a roll is said in words, for the tooltip and the screen reader: "open, 483 g" or "in AMS A1, 412 g". */
export function rollWords(entry) {
  const where = entry.slot ? `${t('stock.in_ams', { slot: entry.slot.label })}${entry.slot.printer ? ` (${entry.slot.printer})` : ''}` : t(ROLL_WORD[entry.state]);
  return `${where}, ${fmt(entry.roll.remaining_g, 0)} g${entry.slot?.active ? ` · ${t('stock.printing_now')}` : ''}`;
}

/** The spool of one roll, with what it is. */
export function rollIcon(entry, colour, size) {
  return spoolIcon(colour, size, { state: entry.state, fill: rollFill(entry.roll) });
}

/** One kind of filament in stock as a tile: what is left of it in all, and on each roll. `loaded(roll)` says whether a roll sits in a printer (null: no). */
export function stockTile(g, loaded = () => null) {
  const entries = rollsOf(g, loaded);
  const ams = amsLabel(g, loaded);
  const kind = !entries.length ? null : (entries.some((e) => e.slot) ? 'ams' : (entries.every((e) => e.state === 'sealed') ? 'sealed' : 'open'));
  const whole = entries.reduce((n, e) => n + (Number(e.roll.roll_weight_g) || 0), 0);
  const fillOf = whole > 0 ? Number(g.remaining_g) / whole : 1;                                  // how full the kind is, all rolls together
  return h('div', { class: ['tile', g.roll_count ? '' : 'out', g.low ? 'low' : ''].join(' ').trim() },
    h('div', { class: 'tile-top' }, spoolIcon(colourOf(g), 40, kind ? { state: kind, fill: fillOf } : {}), h('strong', { class: 'tile-grams' }, `${fmt(g.remaining_g, 0)} g`)),
    ams ? h('span', { class: `badge-ams${entries.some((e) => e.slot?.active) ? ' printing' : ''}`, title: t('stock.ams_title') }, ams) : null,
    h('strong', { class: 'tile-name' }, spoolName(g, ' · ')),
    h('p', { class: 'muted tile-meta' }, [g.material, g.roll_count ? t('stock.rolls', { n: g.roll_count }) : t('stock.sold_out')].filter(Boolean).join(' · ')),
    entries.length ? h('div', { class: 'roll-dots', role: 'img', 'aria-label': [rollSummary(g, loaded), ams].filter(Boolean).join(' · ') },
      entries.map((e) => h('span', { class: 'roll-dot', title: rollWords(e) }, rollIcon(e, colourOf(g), 16)))) : null,
    g.roll_count ? h('p', { class: 'muted tile-weights' }, t('stock.per_roll', { weights: g.rolls.map((r) => `${fmt(r.remaining_g, 0)} g`).join(', ') })) : null,
    Number(g.reserved_g) > 0 ? h('p', { class: Number(g.available_g) < 0 ? 'tile-reserved over' : 'tile-reserved' },
      `${t('stock.reserved', { n: fmt(g.reserved_g, 0) })} · ${t('stock.available', { n: fmt(g.available_g, 0) })}`) : null,
    g.notify_low && g.low ? h('p', { class: 'stock-low' }, t('stock.low_badge')) : null);
}

/** One kind of filament in stock as a row of the shelf: its name and, along the shelf, one spool for each roll. */
export function stockShelfRow(g, loaded = () => null) {
  const entries = rollsOf(g, loaded);
  return h('li', { class: ['shelf-row', g.roll_count ? '' : 'out', g.low ? 'low' : ''].join(' ').trim() },
    h('div', { class: 'shelf-name' }, h('strong', {}, spoolName(g, ' · ')),
      h('span', { class: 'muted' }, [g.material, g.roll_count ? rollSummary(g, loaded) : t('stock.sold_out')].filter(Boolean).join(' · ')),
      g.notify_low && g.low ? h('span', { class: 'badge danger' }, t('stock.low_badge')) : null),
    h('div', { class: 'shelf-rolls' }, entries.map((e) => h('span', { class: `shelf-roll${e.slot?.active ? ' printing' : ''}`, role: 'img', title: rollWords(e), 'aria-label': rollWords(e) },
      rollIcon(e, colourOf(g), 34),
      e.slot ? h('span', { class: 'roll-tag' }, e.slot.label) : null,
      e.state !== 'sealed' ? h('span', { class: 'roll-grams' }, fmt(e.roll.remaining_g, 0)) : null))),
    h('strong', { class: 'shelf-total' }, g.roll_count ? `${fmt(g.remaining_g, 0)} g` : '—'));
}
