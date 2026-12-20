import { api } from './api.js';
import { BUILD } from './build.js';
import { formatDate, t } from './i18n.js';
import { enhanceDialog, h, toast } from './ui.js';

// "What's new": what changed in a release and which bugs were fixed, written once per pull request in both languages (scripts/changelog.py) and read
// from the server in the language of the app. It opens by itself once, the first time the app runs after an update, and Settings -> About has a button
// to read it again. Nothing here is about the installation, so everybody who is signed in gets the pop-up (the button is where the update check is).
const SEEN_KEY = 'pp-whatsnew-seen';              // the release this browser last showed the pop-up for
const SEMVER = /^\d+\.\d+\.\d+$/;
const KINDS = [['new', 'whatsnew.new', 'ok'], ['improved', 'whatsnew.improved', ''], ['fix', 'whatsnew.fix', 'warn']];

const seen = () => { try { return localStorage.getItem(SEEN_KEY) || ''; } catch { return ''; } };          // storage can be absent
const remember = (version) => { try { localStorage.setItem(SEEN_KEY, version); } catch { /* storage can be absent */ } };

/** One release: its number and day, and its entries under New, Improved and Fixed. */
function release({ version, date, entries }) {
  return h('section', { class: 'whatsnew-release' },
    h('h3', {}, `v${version}`, date ? h('span', { class: 'muted' }, ` · ${formatDate(`${date}T12:00:00`, { dateStyle: 'long' })}`) : null),
    KINDS.map(([kind, key, tone]) => {
      const items = entries.filter((entry) => entry.type === kind);
      return items.length ? h('div', { class: 'whatsnew-group' },
        h('span', { class: `pill ${tone}` }, t(key)),
        h('ul', {}, items.map((entry) => h('li', {}, entry.text)))) : null;
    }));
}

/** The pop-up with these releases (newest first); resolves when it is closed. */
function show(versions, title) {
  return new Promise((resolve) => {
    const dialog = enhanceDialog(h('dialog', { class: 'glass sheet whatsnew', 'aria-labelledby': 'whatsnew-title' },
      h('h2', { id: 'whatsnew-title' }, title),
      h('div', { class: 'stack' }, versions.map(release)),
      h('div', { class: 'row end' }, h('button', { class: 'btn primary', type: 'button', onclick: () => dialog.requestClose() }, t('common.close')))));
    dialog.addEventListener('close', () => { dialog.remove(); resolve(); });
    document.body.append(dialog);
    dialog.showModal();
  });
}

/** After sign-in: the first time this release runs here, show what came with it since the release shown before (only the latest one when none was
 *  shown yet). A development build, a release with nothing written, or a server that cannot be asked shows nothing; what is not shown is not retried. */
export async function initWhatsNew() {
  const current = BUILD.version;
  if (!SEMVER.test(current) || seen() === current) return;
  let data;
  try {
    data = await api('GET', SEMVER.test(seen()) ? `/api/whats-new?since=${seen()}` : '/api/whats-new?limit=1');
  } catch { return; }
  remember(current);                              // once: not again on the next page load, whether it was read or not
  if (data?.versions?.length) await show(data.versions, t('whatsnew.title_after', { version: `v${current}` }));
}

/** The button in Settings -> About: the whole history, newest first. */
export async function openWhatsNew() {
  try {
    const data = await api('GET', '/api/whats-new');
    if (data?.versions?.length) await show(data.versions, t('whatsnew.title'));
    else toast(t('whatsnew.none'));
  } catch (error) {
    toast(error?.message || t('whatsnew.failed'), 'error');
  }
}
