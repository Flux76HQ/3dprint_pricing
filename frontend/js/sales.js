import { api } from './api.js';
import { formatDate, t } from './i18n.js';
import { money, fill, fmt, h, switchRow, toast } from './ui.js';

// What the orders earned: revenue (excl. VAT), cost and the margin that is left, over a week, a month or a year. The figures are the server's
// (`reports.py`); this page only draws them: the totals of now, a chart of the chosen period and the orders behind it.
const PERIODS = ['week', 'month', 'quarter', 'year', 'months'];
const PERIOD_KEYS = { week: 'sales.week', month: 'sales.month', quarter: 'sales.quarter', year: 'sales.year', months: 'sales.months' };
const NOW_PERIODS = ['week', 'month', 'quarter', 'year'];
const NOW_KEYS = { week: 'sales.this_week', month: 'sales.this_month', quarter: 'sales.this_quarter', year: 'sales.this_year' };
const MONTH_BARS = ['quarter', 'year', 'months'];                                // a bar per month; the other windows have one per day
const MIN_MONTHS = 2, MAX_MONTHS = 24;
const day = (iso, options) => formatDate(`${iso}T12:00:00`, options);       // a date without a time: noon keeps it on that day in every time zone

/** The words that name the window being looked at: "23 nov – 29 nov 2026", "november 2026", "Q4 2026", "2026", "aug – nov 2026". */
function windowLabel(data) {
  if (data.period === 'quarter') return `${t('sales.quarter_short')}${Math.floor((Number(data.start.slice(5, 7)) - 1) / 3) + 1} ${data.start.slice(0, 4)}`;
  if (data.period === 'months') return `${day(data.start, { month: 'short', year: data.start.slice(0, 4) === data.end.slice(0, 4) ? undefined : 'numeric' })} – ${day(data.end, { month: 'short', year: 'numeric' })}`;
  if (data.period === 'year') return day(data.start, { year: 'numeric' });
  if (data.period === 'month') return day(data.start, { month: 'long', year: 'numeric' });
  return `${day(data.start, { day: 'numeric', month: 'short' })} – ${day(data.end, { day: 'numeric', month: 'short', year: 'numeric' })}`;
}

const stat = (label, value, cls = '') => h('div', { class: cls }, h('dt', {}, label), h('dd', {}, value));
const pct = (v) => (v == null ? '—' : `${fmt(v, 1)}%`);

/** One bar per day (week, month) or month (quarter, year, months): the cost at the bottom, the margin on top, so the height is the revenue. A bar whose cost is
 *  above its revenue (discounts) is as high as its cost, all of it cost, and drawn as a loss. */
function chart(data) {
  const high = (b) => Math.max(Number(b.revenue), Number(b.cost));
  const top = Math.max(...data.buckets.map(high), 0);
  const perMonth = MONTH_BARS.includes(data.period);
  const label = (b) => (perMonth ? day(b.date, { month: 'short' }) : data.period === 'week' ? day(b.date, { weekday: 'short' }) : String(Number(b.date.slice(8))));
  const bars = data.buckets.map((b) => {
    const cost = h('span', { class: 'bar-cost' });
    const margin = h('span', { class: 'bar-margin' });
    const stack = h('span', { class: 'bar-stack' }, margin, cost);
    const revenue = Number(b.revenue), spent = Number(b.cost), size = high(b);
    stack.style.height = `${top > 0 ? size / top * 100 : 0}%`;
    if (size > 0) { cost.style.height = `${spent / size * 100}%`; margin.style.height = `${Math.max(revenue - spent, 0) / size * 100}%`; }
    return h('li', { class: `bar${Number(b.margin) < 0 ? ' loss' : ''}`, title: `${perMonth ? day(b.date, { month: 'long', year: data.period === 'months' ? 'numeric' : undefined }) : day(b.date, { day: 'numeric', month: 'short' })}: ${t('sales.revenue')} ${money(b.revenue)} · ${t('sales.cost')} ${money(b.cost)} · ${t('sales.margin')} ${money(b.margin)}` },
      h('span', { class: 'bar-area' }, stack), h('span', { class: 'bar-label muted' }, label(b)));
  });
  return h('div', { class: 'glass card stack' },
    h('div', { class: 'chart-head' }, h('h2', {}, t('sales.chart_title')),
      h('ul', { class: 'legend' }, h('li', {}, h('i', { class: 'swatch margin' }), t('sales.margin')), h('li', {}, h('i', { class: 'swatch cost' }), t('sales.cost')))),
    top > 0 ? h('ol', { class: `bars bars-${perMonth ? 'year' : data.period}`, role: 'img', 'aria-label': t('sales.chart_title') }, bars) : h('p', { class: 'muted' }, t('sales.nothing')));
}

function ordersTable(data) {
  const totals = data.totals;
  const num = (v, cls = '') => h('td', { class: `num ${cls}`.trim() }, money(v));
  return h('div', { class: 'table-wrap glass card' }, h('table', { class: 'data-table sales-table' },
    h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, t('sales.order')), h('th', { scope: 'col', class: 'wide' }, t('sales.date')), h('th', { scope: 'col', class: 'num' }, t('sales.revenue')),
      h('th', { scope: 'col', class: 'num' }, t('sales.cost')), h('th', { scope: 'col', class: 'num' }, t('sales.margin')))),
    h('tbody', {}, data.orders.map((o) => h('tr', { class: 'opens', onclick: () => { location.hash = `#/bestellingen/${o.id}`; } },
      h('th', { scope: 'row' }, h('a', { href: `#/bestellingen/${o.id}`, onclick: (e) => e.stopPropagation() }, o.subject || t('orders.number', { n: o.number })),
        h('div', { class: 'cell-sub muted' }, o.customer_name)),
      h('td', { class: 'wide' }, day(o.order_date, { day: 'numeric', month: 'short' })), num(o.revenue), num(o.cost), num(o.margin, 'strong')))),
    h('tfoot', {}, h('tr', {}, h('th', { scope: 'row', colspan: 2 }, t('sales.total_of', { n: totals.orders })), num(totals.revenue, 'strong'), num(totals.cost, 'strong'), num(totals.margin, 'strong')))));
}

/** The sales overview page. */
export function salesView() {
  const state = { period: 'month', offset: 0, count: 3, include_open: false };
  const root = h('section', { class: 'page sales' });
  const body = h('div', { class: 'stack' });
  let seq = 0;

  const periodButtons = h('div', { class: 'chips', role: 'group', 'aria-label': t('sales.period') });
  const drawPeriods = () => periodButtons.replaceChildren(...PERIODS.map((p) => h('button', { type: 'button', class: 'seg', 'aria-pressed': String(state.period === p),
    onclick: () => { state.period = p; state.offset = 0; load(); } }, t(PERIOD_KEYS[p]))));
  // "Maanden": how many months the window holds (2 to 24); it ends with the current month and the arrows move it by that many months.
  const countInput = h('input', { type: 'number', inputmode: 'numeric', min: String(MIN_MONTHS), max: String(MAX_MONTHS), step: '1', value: String(state.count), class: 'months-count',
    'aria-label': t('sales.months_count'), onchange: () => { const n = Math.round(Number(countInput.value)); state.count = Math.min(Math.max(Number.isFinite(n) ? n : state.count, MIN_MONTHS), MAX_MONTHS); countInput.value = String(state.count); state.offset = 0; load(); } });
  const countField = h('label', { class: 'months-field' }, countInput, h('span', { class: 'muted' }, t('sales.months_unit')));
  const drawCount = () => { countField.hidden = state.period !== 'months'; };

  async function load() {
    const mine = ++seq;
    drawPeriods();
    drawCount();
    try {
      const data = await api('GET', `/api/reports/sales?period=${state.period}&offset=${state.offset}&count=${state.count}&include_open=${state.include_open}`);
      if (mine === seq) draw(data);
    } catch (e) { toast(e.message, 'error'); }
  }

  function draw(data) {
    const nowCard = (p) => h('div', { class: 'glass card stack' }, h('h3', {}, t(NOW_KEYS[p])),
      h('p', { class: 'big' }, money(data.now[p].margin)),
      h('dl', { class: 'stats' }, stat(t('sales.revenue'), money(data.now[p].revenue)), stat(t('sales.cost'), money(data.now[p].cost)), stat(t('sales.orders'), String(data.now[p].orders))));
    const totals = data.totals;
    fill(body,
      h('div', { class: 'cards sales-now' }, NOW_PERIODS.map(nowCard)),
      h('div', { class: 'glass card stack' },
        h('div', { class: 'row sales-nav' },
          h('div', { class: 'row' }, periodButtons, countField),
          h('div', { class: 'btn-group', role: 'group', 'aria-label': t('sales.move') },
            h('button', { class: 'btn tool', type: 'button', title: t('sales.previous'), 'aria-label': t('sales.previous'), onclick: () => { state.offset -= 1; load(); } }, '‹'),
            h('button', { class: 'btn tool', type: 'button', disabled: state.offset === 0, onclick: () => { state.offset = 0; load(); } }, t('sales.today')),
            h('button', { class: 'btn tool', type: 'button', title: t('sales.next'), 'aria-label': t('sales.next'), onclick: () => { state.offset += 1; load(); } }, '›'))),
        h('h2', {}, windowLabel(data)),
        h('dl', { class: 'stats' }, stat(t('sales.revenue'), money(totals.revenue)), stat(t('sales.cost'), money(totals.cost)), stat(t('sales.margin'), money(totals.margin), 'strong'),
          stat(t('sales.margin_pct'), pct(totals.margin_pct)), stat(t('sales.orders'), String(totals.orders))),
        totals.unknown_cost_lines ? h('p', { class: 'hint' }, t('sales.unknown_cost', { n: totals.unknown_cost_lines })) : null,
        switchRow(t('sales.include_open'), t('sales.include_open_hint'), state.include_open, (on) => { state.include_open = on; load(); })),
      chart(data),
      data.orders.length ? ordersTable(data) : h('p', { class: 'muted' }, t('sales.nothing')));
  }

  fill(root, h('header', { class: 'page-head' }, h('div', {}, h('h1', {}, t('sales.title')))), h('p', { class: 'page-intro muted' }, t('sales.intro')), body);
  load();
  return root;
}
