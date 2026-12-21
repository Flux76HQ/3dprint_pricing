// The slicer's picture of one build plate, small, to see at a glance what lies on it. With a mouse, hovering (or focusing) it shows the picture larger beside
// it; a tap or a click opens it in the picture pop-up (touch has no hover). The picture is the server's (`GET /api/print-files/<id>/preview?plate=<n>`); a plate the
// slicer left no picture of has none, and then nothing is drawn (the caller only asks for a plate that says `picture`).
import { openLightbox } from './lightbox.js';
import { t } from './i18n.js';
import { h } from './ui.js';

export const plateUrl = (fileId, plate) => `/api/print-files/${fileId}/preview?plate=${plate}`;

const SIZE = 320;            // the width of the enlarged picture, in pixels (smaller on a narrow screen: see the style sheet)
const GAP = 16;
let pop = null;
let popImage = null;

/** The one floating picture every thumbnail shares, made when it is first needed. */
function popup() {
  if (!pop) {
    popImage = h('img', { alt: '', decoding: 'async' });
    pop = h('div', { class: 'plate-pop', role: 'presentation', hidden: true }, popImage);
    document.body.append(pop);
  }
  return pop;
}

/** Puts the enlarged picture next to `x, y` (a point in the window), on the side and at the height where it fits. */
function place(x, y) {
  const box = popup();
  const width = box.offsetWidth || SIZE;
  const height = box.offsetHeight || SIZE;
  const left = x + GAP + width <= window.innerWidth ? x + GAP : Math.max(8, x - GAP - width);
  box.style.left = `${left}px`;
  box.style.top = `${Math.min(Math.max(8, y - height / 2), Math.max(8, window.innerHeight - height - 8))}px`;
}

const show = (src, x, y) => { const box = popup(); if (popImage.getAttribute('src') !== src) popImage.setAttribute('src', src); box.hidden = false; place(x, y); };
const hide = () => { if (pop) pop.hidden = true; };

/** A button with the small picture of plate `plate` of print file `fileId`. `label` names what is on it (for the screen reader, the pop-up and the title). */
export function plateThumb(fileId, plate, label) {
  const src = plateUrl(fileId, plate);
  const image = h('img', { class: 'cover-thumb', src, alt: '', loading: 'lazy', decoding: 'async' });
  const button = h('button', { class: 'cover-open plate-thumb', type: 'button', 'aria-label': t('plate.enlarge', { name: label }),
    onclick: () => { hide(); openLightbox([{ src, alt: label, title: label }], 0); },
    onpointerenter: (e) => { if (e.pointerType === 'mouse') show(src, e.clientX, e.clientY); },
    onpointermove: (e) => { if (e.pointerType === 'mouse' && pop && !pop.hidden) place(e.clientX, e.clientY); },
    onpointerleave: hide,
    onfocus: () => { const r = button.getBoundingClientRect(); show(src, r.right, r.top + r.height / 2); },
    onblur: hide }, image);
  image.addEventListener('error', () => button.remove());                // a picture that cannot be read leaves no broken frame behind
  return button;
}

/** What a plate is called on screen: the name it was given, else what stands on it, else nothing (the caller adds the number). */
export function plateTitle(plate) {
  return plate.name || plate.plate_name || (plate.objects || []).slice(0, 3).join(', ') + ((plate.objects || []).length > 3 ? '…' : '');
}
