import { api } from './api.js';
import { t } from './i18n.js';
import { colourOf, spoolIcon } from './filament-ui.js';
import { fill, fmt, h, spoolName, toast } from './ui.js';

// The stock at a glance, next to the sales overview: which filament is nearly out (less than a kilo of a kind) and exactly how many there are of every
// packaging item, part and accessory. The figures are the server's (`GET /api/stock-overview`); this page only draws them.
const qty = (v) => String(Math.round(Number(v || 0) * 1000) / 1000);
const stat = (label, value, cls = '') => h('div', { class: cls }, h('dt', {}, label), h('dd', {}, value));

function lowFilament(data) {
  const rows = data.low_filament;
  return h('div', { class: 'glass card stack' },
    h('div', { class: 'chart-head' }, h('h2', {}, t('stockov.filament_title', { n: fmt(data.limit_g, 0) })), h('a', { href: '#/filament' }, t('stockov.open_filament'))),
    rows.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'data-table' },
      h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('nav.filament')), h('th', { scope: 'col', class: 'wide' }, t('sort.material')),
        h('th', { scope: 'col', class: 'num' }, t('sort.rolls')), h('th', { scope: 'col', class: 'num' }, t('sort.left')), h('th', { scope: 'col', class: 'num wide' }, t('stock.available_short')))),
      h('tbody', {}, rows.map((g) => h('tr', { class: 'opens', onclick: () => { location.hash = '#/filament'; } },
        h('th', { scope: 'row' }, h('div', { class: 'cell-main' }, spoolIcon(colourOf(g), 28), h('span', { class: 'cell-title' }, spoolName(g, ' · ')))),
        h('td', { class: 'wide' }, g.material || '—'), h('td', { class: 'num' }, String(g.roll_count)),
        h('td', { class: `num strong${Number(g.remaining_g) <= 0 ? ' stock-out' : ''}` }, `${fmt(g.remaining_g, 0)} g`),
        h('td', { class: `num wide${Number(g.available_g) < 0 ? ' stock-out' : ''}` }, `${fmt(g.available_g, 0)} g`)))))) : h('p', { class: 'muted' }, t('stockov.filament_none', { n: fmt(data.limit_g, 0) })));
}

function itemsCard(title, route, items) {
  return h('div', { class: 'glass card stack' },
    h('div', { class: 'chart-head' }, h('h2', {}, title), h('a', { href: route }, t('stockov.open_list'))),
    items.length ? h('div', { class: 'table-wrap' }, h('table', { class: 'data-table' },
      h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('common.name')), h('th', { scope: 'col', class: 'num' }, t('stock.on_hand')))),
      h('tbody', {}, items.map((i) => h('tr', { class: 'opens', onclick: () => { location.hash = route; } }, h('th', { scope: 'row' }, i.name),
        h('td', { class: `num strong${Number(i.stock) <= 0 ? ' stock-out' : ''}` }, `${qty(i.stock)}${i.unit && i.unit !== 'stuks' ? ` ${i.unit}` : ''}`)))))) : h('p', { class: 'muted' }, t('stockov.none')));
}

/** The stock overview page. */
export function stockOverviewView() {
  const body = h('div', { class: 'stack' });
  const root = h('section', { class: 'page stock-overview' },
    h('header', { class: 'page-head' }, h('div', {}, h('h1', {}, t('stockov.title')))), h('p', { class: 'page-intro muted' }, t('stockov.intro')), body);

  function draw(data) {
    const out = (items) => items.filter((i) => Number(i.stock) <= 0).length;
    const tile = (label, big, rows, route) => h('a', { class: 'glass card stack link-card', href: route }, h('h3', {}, label),
      h('p', { class: 'big' }, big),
      h('dl', { class: 'stats' }, ...rows));
    fill(body,
      h('div', { class: 'cards sales-now' },
        tile(t('stockov.tile_filament'), String(data.low_filament.length), [stat(t('stockov.kinds'), String(data.filament_kinds))], '#/filament'),
        tile(t('nav.packaging'), String(data.packaging.length), [stat(t('stockov.out'), String(out(data.packaging)), out(data.packaging) > 0 ? 'stock-out' : '')], '#/verpakking'),
        tile(t('parts.title'), String(data.parts.length), [stat(t('stockov.out'), String(out(data.parts)), out(data.parts) > 0 ? 'stock-out' : '')], '#/onderdelen'),
        tile(t('accessories.title'), String(data.accessories.length), [stat(t('stockov.out'), String(out(data.accessories)), out(data.accessories) > 0 ? 'stock-out' : '')], '#/onderdelen/accessoires')),
      lowFilament(data),
      itemsCard(t('nav.packaging'), '#/verpakking', data.packaging),
      itemsCard(t('parts.title'), '#/onderdelen', data.parts),
      itemsCard(t('accessories.title'), '#/onderdelen/accessoires', data.accessories));
  }

  api('GET', '/api/stock-overview').then(draw).catch((e) => toast(e.message, 'error'));
  return root;
}
