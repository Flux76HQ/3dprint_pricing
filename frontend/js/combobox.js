import { fill, h } from './ui.js';

// A pull-down that can also be typed in: it looks and works like the `select` it replaces (tap or click opens the list, an arrow key and Enter pick), and what is
// typed narrows the list down. Every word typed has to be in the option (name, material, an ID, a barcode, in any case and without accents), in any order, so
// "bambu 10103" and "10103 pla" both find the same roll. The ARIA 1.2 pattern for an editable combobox with a list: the input has the focus the whole time and
// points at the highlighted option (`aria-activedescendant`), the options are never focused.
//
// `options` is a list of `{ value, label, search?, group?, swatch?, meta? }` in the order they are shown: `label` is what the option says (and what the field says once it
// is chosen), `search` is the text that is searched (default: the label), `group` a heading shown before its first option, `swatch` a colour (#rrggbb) shown as a dot,
// `meta` a short text shown after the label in the list only (a colour code), and searched too when `search` is not given.
// `onPick(value)` is called with the value of the option chosen.

const fold = (text) => String(text || '').normalize('NFKD').replace(/[̀-ͯ]/g, '').toLowerCase();

/** Whether every word of `query` is somewhere in `search` (already folded). An empty query matches everything. */
export const matches = (search, query) => fold(query).split(/\s+/).filter(Boolean).every((word) => search.includes(word));

const ROOM = 240;                                   // px: less room than this below the field, and more above it, opens the list upwards (a phone's keyboard)

export function comboBox({ options, value = '', placeholder = '', empty = '', onPick }) {
  const items = options.map((o) => ({ ...o, search: fold(o.search ?? [o.label, o.meta].filter(Boolean).join(' ')) }));
  const listId = `cb${Math.random().toString(36).slice(2, 9)}`;
  let current = value;
  let query = '';
  let shown = [];
  let rows = [];                                     // the <li> of each option that is shown
  let active = -1;
  let isOpen = false;

  const text = () => items.find((o) => o.value === current)?.label ?? '';
  const input = h('input', { type: 'text', role: 'combobox', 'aria-autocomplete': 'list', 'aria-expanded': 'false', 'aria-controls': listId, autocomplete: 'off',
    autocapitalize: 'off', spellcheck: 'false', enterkeyhint: 'done', placeholder, value: text(), title: text() });
  const list = h('ul', { id: listId, role: 'listbox', class: 'combo-list', hidden: true });
  const wrap = h('div', { class: 'combo' }, input, list);
  // `field()` puts its label's id on the element it is given: that has to be the input, or the label would point at a box.
  Object.defineProperty(wrap, 'id', { configurable: true, get: () => input.id, set: (v) => { input.id = v; } });

  function mark(scroll = false) {
    rows.forEach((li, i) => li.classList.toggle('active', i === active));
    if (active >= 0 && rows[active]) {
      input.setAttribute('aria-activedescendant', rows[active].id);
      if (scroll) rows[active].scrollIntoView({ block: 'nearest' });
    } else input.removeAttribute('aria-activedescendant');
  }

  function draw() {
    shown = items.filter((o) => matches(o.search, query));
    rows = [];
    const children = [];
    let group;
    shown.forEach((o, i) => {
      if (o.group && o.group !== group) children.push(h('li', { class: 'combo-group', role: 'presentation' }, o.group));
      group = o.group;
      const dot = h('span', { class: 'combo-dot', 'aria-hidden': 'true' });
      if (o.swatch) dot.style.background = o.swatch; else dot.classList.add('none');
      const li = h('li', { id: `${listId}-${i}`, role: 'option', class: 'combo-option', 'aria-selected': String(o.value === current), onclick: () => pick(o),
        onpointermove: () => { if (active !== i) { active = i; mark(); } } }, dot, h('span', { class: 'combo-text' }, o.label), o.meta ? h('code', { class: 'combo-meta' }, o.meta) : null);
      rows.push(li);
      children.push(li);
    });
    if (!shown.length) children.push(h('li', { class: 'combo-empty', role: 'presentation' }, empty));
    fill(list, children);
  }

  function place() {
    let view = window.visualViewport ? window.visualViewport.height : window.innerHeight;
    const bar = document.querySelector('.tabbar');           // the bar at the foot of a phone is drawn over the page: what is below it is not room
    if (bar && bar.getClientRects().length && getComputedStyle(bar).position === 'fixed') view = Math.min(view, bar.getBoundingClientRect().top);
    const box = input.getBoundingClientRect();
    const below = view - box.bottom;
    const up = below < ROOM && box.top > below;
    wrap.classList.toggle('up', up);
    list.style.maxHeight = `${Math.max(160, Math.min(352, (up ? box.top : below) - 12))}px`;
    // In a narrow card the field is only a part of a row, and a name has to be read whole: the list then takes the width of the card (as far as 30rem).
    const card = (wrap.closest('.card') || document.body).getBoundingClientRect();
    const width = Math.max(box.width, Math.min(card.width - 16, 480));
    const wider = width > box.width + 1;
    list.style.width = wider ? `${width}px` : '';
    list.style.right = wider ? 'auto' : '';
    list.style.left = wider ? `${card.left + 8 - box.left}px` : '';
  }

  function open() {
    if (isOpen) return;
    isOpen = true;
    query = '';
    draw();
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
    wrap.closest('.card')?.classList.add('combo-raised');    // the card below would be painted over the list: every card is a layer of its own
    place();
    active = shown.findIndex((o) => o.value === current);
    mark(true);
  }

  function close() {
    if (!isOpen) return;
    isOpen = false;
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    wrap.closest('.card')?.classList.remove('combo-raised');
    input.value = text();                                    // what was typed and not chosen is not kept
  }

  function pick(option) {
    current = option.value;
    close();
    input.title = text();
    if (onPick) onPick(option.value);
  }

  function move(step) {
    if (!shown.length) return;
    active = Math.min(Math.max(active + step, 0), shown.length - 1);
    mark(true);
  }

  input.addEventListener('focus', () => { open(); setTimeout(() => input.select(), 0); });
  input.addEventListener('click', open);                     // closed with Escape and still in the field
  input.addEventListener('blur', close);
  input.addEventListener('input', () => {
    open();
    query = input.value;
    draw();
    active = query.trim() && shown.length ? 0 : shown.findIndex((o) => o.value === current);     // typed: Enter takes the first one found
    mark(true);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (isOpen) move(e.key === 'ArrowDown' ? 1 : -1); else open();
    } else if (e.key === 'Enter' && isOpen && shown[active]) {
      e.preventDefault();
      pick(shown[active]);
    } else if (e.key === 'Escape' && isOpen) {
      e.preventDefault();
      e.stopPropagation();
      close();
    }
  });
  // A press on the list must not take the focus from the field: the field would close the list before the click was done.
  list.addEventListener('mousedown', (e) => e.preventDefault());
  return wrap;
}
