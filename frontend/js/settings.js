import { aiLogCard, aiSettingsCard, aiUsageCard } from './ai-images.js';
import { api, confirmWithPasskey, createPasskey, downloadFile, sendFile, upload } from './api.js';
import { filamentLibraryCards } from './filament-library.js';
import { iosSteps, installState, onInstallChange, promptInstall } from './install.js';
import { formatDate, formatDateTime, formatTime, getLocale, t } from './i18n.js';

// The currencies the server accepts (`preferences.CURRENCIES`, kept equal by a test), each shown as "US dollar (USD)" in the language of the screen.
const CURRENCIES = ['EUR', 'USD', 'GBP', 'CAD', 'AUD', 'CHF', 'SEK', 'NOK', 'DKK', 'PLN', 'CZK'];
const currencyName = (code) => {
  try { return `${new Intl.DisplayNames(getLocale(), { type: 'currency' }).of(code)} (${code})`; } catch { return code; }
};
import { langSwitch } from './langswitch.js';
import { aiAppsCards } from './ai-apps.js';
import { integrationsCards } from './integrations.js';
import { confirmIdentity, passwordCard } from './password.js';
import { currentSubscription, disablePush, enablePush, forgetPush, pushSupport, thisDeviceFingerprint } from './push.js';
import { applyNavGlass, confirmDialog, fmt, ROUNDINGS, field, fill, h, icon, navStyle, numberInput, saveBlob, switchRow, toast } from './ui.js';
import { BUILD } from './build.js';
import { sourceCards } from './sources.js';
import { usersCards } from './users.js';
import { checkRelease, initRelease, releaseStatus } from './release.js';
import { openWhatsNew } from './whatsnew.js';
import { checkForUpdate, loadedVersion } from './updates.js';

// [value, label key]: labels are looked up when drawn, so they follow the language.
export const ACCENTS = [
  ['#6c5ce7', 'accent.violet'], ['#0a84ff', 'accent.blue'], ['#5e5ce6', 'accent.indigo'], ['#bf5af2', 'accent.purple'],
  ['#e0457b', 'accent.pink'], ['#e5484d', 'accent.red'], ['#d9730d', 'accent.orange'], ['#2f9e44', 'accent.green'], ['#0c9aa6', 'accent.teal'],
  ['#b0213f', 'accent.bordeaux'], ['#475569', 'accent.graphite'],
];
const THEMES = [['system', 'theme.system'], ['light', 'theme.light'], ['dark', 'theme.dark']];

function installCard() {
  const body = h('div', { class: 'stack' });
  const draw = () => {
    const state = installState();
    if (state === 'installed') body.replaceChildren(h('p', { class: 'status-line' }, t('install.installed')));
    else if (state === 'prompt') {
      body.replaceChildren(h('p', {}, t('install.intro')),
        h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button', onclick: async () => { await promptInstall(); draw(); } }, t('install.app'))));
    } else if (state === 'ios') {
      body.replaceChildren(h('p', {}, iosSteps()), h('p', { class: 'muted' }, t('install.ios_push')));
    } else {
      body.replaceChildren(h('p', { class: 'muted' }, t('install.unavailable')));
    }
  };
  draw();
  let seen = false;
  const off = onInstallChange(() => {            // stop listening once this screen has been replaced
    if (body.isConnected) seen = true; else if (seen) { off(); return; }
    draw();
  });
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('install.app')), body);
}

// The reasons the server can give for a failed check (updates.ERROR_KEYS), each with its sentence.
const RELEASE_ERRORS = { rate_limit: 'release.err.rate_limit', ssl: 'release.err.ssl', timeout: 'release.err.timeout',
  connection: 'release.err.connection', unexpected: 'release.err.unexpected' };

/** Settings -> Beheer -> Over -> Updatecontrole (release.js): the installed and the latest version, which of the states it is in, when it was last
 *  checked, and how to update. "Check now" also asks whether this screen is behind the server (updates.js), which shows its own banner. */
function updateCard() {
  const body = h('div', { class: 'stack' });
  let busy = false;
  const row = (label, value) => h('div', { class: 'kv' }, h('span', { class: 'muted' }, label), h('strong', {}, value));
  const notice = (kind, text) => h('div', { class: `notice ${kind}`, role: kind === 'error' ? 'alert' : 'status' }, h('p', {}, text));
  const draw = () => {
    const s = releaseStatus();
    const loaded = loadedVersion();
    const parts = [
      row(t('release.installed'), s ? `v${s.current}` : loaded ? `v${loaded.version}` : t('updates.unknown')),
      row(t('release.latest'), s?.latest ? `v${s.latest}` : '–'),
    ];
    if (!s) parts.push(notice('muted', t('release.unknown')));
    else if (!s.enabled) parts.push(notice('muted', t('release.disabled')));
    else {
      if (s.error) parts.push(notice('error', t('release.failed', { reason: t(RELEASE_ERRORS[s.error] || RELEASE_ERRORS.unexpected, { detail: s.errorDetail }) })));
      if (s.available) parts.push(notice('info', t('release.available', { latest: `v${s.latest}`, current: `v${s.current}` })), h('p', { class: 'muted' }, t('release.how')));
      else if (s.latest) parts.push(notice('ok', t('release.uptodate')));
      else if (!s.error) parts.push(notice('muted', t('release.none')));
      if (s.checkedAt) parts.push(h('p', { class: 'hint' }, t('release.checked', { when: when(s.checkedAt) })));
    }
    if (BUILD.channel === 'beta') parts.push(h('p', { class: 'hint' }, t('release.beta')));
    const buttons = [];
    if (s?.enabled !== false) buttons.push(h('button', { class: 'btn primary', type: 'button', disabled: busy, onclick: check }, t('release.check')));
    buttons.push(h('button', { class: 'btn', type: 'button', onclick: openWhatsNew }, t('whatsnew.button')));
    if (s?.url) buttons.push(h('a', { class: 'btn', href: s.url, target: '_blank', rel: 'noopener noreferrer' }, t('release.notes')));
    if (buttons.length) parts.push(h('div', { class: 'row' }, buttons));
    parts.push(h('p', { class: 'hint' }, t('release.privacy')));
    body.replaceChildren(...parts);
  };
  async function check() {
    busy = true; draw();
    await Promise.all([checkRelease(), checkForUpdate()]);
    busy = false; draw();
  }
  draw();
  if (!releaseStatus()) initRelease().then(draw);               // opened before the first answer arrived
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('release.title')), h('p', { class: 'muted' }, t('release.intro')), body);
}

const DEFAULT_QUIET = () => ({ enabled: false, start: '22:00', end: '07:00', tz: Intl.DateTimeFormat().resolvedOptions().timeZone || 'Europe/Amsterdam' });

// The thresholds of the low-stock notification: one for every kind of filament and an optional one per material. Which kinds
// are watched is chosen on the rolls. Saving a field does not redraw the card (that would take the focus from the field you
// tab to); only a refused value does.
function lowStockRows(ctx, stock, redraw) {
  const low = { threshold_g: 500, materials: {}, ...(ctx.prefs.low_stock || {}) };
  const save = async (change) => {
    const saved = await ctx.setPrefs({ low_stock: { ...low, ...change } });
    if (saved) Object.assign(low, change); else redraw();
    return saved;
  };
  const whole = (v) => (/^\d+$/.test(v) ? Number(v) : v);                // anything else goes to the server, which says what is wrong
  const own = [];
  const rows = [h('strong', {}, t('notify.low_stock')), h('p', { class: 'muted' }, t('notify.low_stock_hint')),
    field(t('notify.low_default'), h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', value: low.threshold_g,
      onchange: async (e) => { if (await save({ threshold_g: whole(e.target.value.trim()) })) own.forEach((i) => { i.placeholder = String(low.threshold_g); }); } }),
    t('notify.low_default_hint'))];
  const materials = ((stock && stock.materials) || []).filter((m) => m.key);
  if (!materials.length) { rows.push(h('p', { class: 'muted' }, t('notify.low_none'))); return rows; }
  rows.push(h('strong', {}, t('notify.low_materials')), h('p', { class: 'muted' }, t('notify.low_materials_hint')));
  for (const m of materials) {
    const input = h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', value: low.materials[m.key] ?? '', placeholder: String(low.threshold_g),
      onchange: (e) => {
        const value = e.target.value.trim();
        const next = { ...low.materials };
        if (value === '') delete next[m.key]; else next[m.key] = whole(value);
        save({ materials: next });
      } });
    own.push(input);
    rows.push(field(m.material, input));
  }
  return rows;
}

// `ctx.prefs` is read when needed, never copied: a copy goes stale the moment a setting is saved.
function notificationsCards(ctx) {
  const { setPrefs } = ctx;
  const body = h('div', { class: 'stack' }, h('p', { class: 'muted' }, t('common.loading')));
  const quietBody = h('div', { class: 'stack' });
  const quietCard = h('div', { class: 'glass card stack', hidden: true }, h('h2', {}, t('notify.quiet')), quietBody);
  let lastResult = '';                                    // survives the redraw that refreshes the device list
  let lastCheck = null;                                   // ... and so does the answer of the connection check

  async function draw() {
    let cfg;
    try { cfg = await api('GET', '/api/push/config'); } catch (e) { body.replaceChildren(h('p', { class: 'error' }, e.message)); return; }
    const support = pushSupport();
    const notes = {
      'ios-install': t('notify.ios_install'),
      unsupported: t('notify.unsupported'),
      denied: t('notify.denied'),
    };
    if (!cfg.configured) { body.replaceChildren(h('p', { class: 'muted' }, t('notify.not_configured'))); return; }
    if (!support.ok) { body.replaceChildren(h('p', { class: 'muted' }, notes[support.reason])); return; }

    const sub = await currentSubscription().catch(() => null);
    const rows = [switchRow(t('notify.this_device'),
      t('notify.this_device_hint'), !!sub, async (on) => {
        try { if (on) await enablePush(cfg.public_key); else await disablePush(); } catch (e) { toast(e.message, 'error'); }
        draw();
      })];

    // Quiet hours are the account's, so they are there whether or not this device is signed up.
    const quiet = { ...DEFAULT_QUIET(), ...(ctx.prefs.quiet_hours || {}) };
    const saveQuiet = async (change) => {
      const saved = await setPrefs({ quiet_hours: { ...quiet, ...change } });
      if (saved) Object.assign(quiet, change);       // later edits build on what was really saved
      else draw();                                    // refused (e.g. unknown timezone): show the saved values again
    };
    quietBody.replaceChildren(
      switchRow(t('notify.quiet_on'), t('notify.quiet_hint'), !!quiet.enabled, (on) => saveQuiet({ enabled: on })),
      h('div', { class: 'time-row' },
        field(t('notify.from'), h('input', { type: 'time', value: quiet.start, onchange: (e) => saveQuiet({ start: e.target.value }) })),
        field(t('notify.to'), h('input', { type: 'time', value: quiet.end, onchange: (e) => saveQuiet({ end: e.target.value }) }))),
      field(t('notify.timezone'), h('input', { type: 'text', value: quiet.tz, autocomplete: 'off', spellcheck: 'false',
        onchange: (e) => saveQuiet({ tz: e.target.value.trim() }) }), t('notify.timezone_hint')));
    quietCard.hidden = false;

    if (sub) {
      const result = h('p', { class: 'status-line', role: 'status' }, lastResult);
      const stock = await api('GET', '/api/spools/stock').catch(() => null);      // the materials there are, for their own thresholds
      const admin = ctx.user.role === 'admin';                            // a new version and the thresholds are the administrator's concern
      rows.push(
        switchRow(t('notify.print_done'), t('notify.print_done_hint'), ctx.prefs.notify_print_done === true,
          (on) => setPrefs({ notify_print_done: on })),
        admin ? switchRow(t('notify.release'), t('notify.release_hint'), ctx.prefs.notify_release !== false,
          (on) => setPrefs({ notify_release: on })) : null,
        ...(admin ? lowStockRows(ctx, stock, draw) : []),
        h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: async () => {
          try {
            const r = await api('POST', '/api/push/test');
            if (r.deferred_until) lastResult = t('notify.test_deferred', { time: formatTime(r.deferred_until, { hour: '2-digit', minute: '2-digit' }) });
            else {
              const failures = (r.results || []).filter((x) => !x.ok).map((x) => `${x.device}: ${x.reason}`);
              lastResult = [r.sent > 0 ? t('notify.test_sent', { n: r.sent }) : t('notify.test_failed'), ...failures].join('\n');
            }
            draw();
          } catch (e) { lastResult = e.message; draw(); }
        } }, t('notify.test'))),
        result,
        h('p', { class: 'muted' }, t('notify.ttl', { hours: cfg.ttl_hours })));
    }
    rows.push(connectionCheck(), await devicesList(draw));
    fill(body, ...rows);
  }
  // Can the server reach the push services at all? Shows which step fails, so "notifications do not arrive" has an answer.
  function connectionCheck() {
    const list = h('ul', { class: 'plain-list', 'aria-live': 'polite' });
    const hint = h('p', { class: 'muted', hidden: true }, t('notify.check_hint'));
    const show = ({ vapid, hosts }) => {                    // the keys first: a bad key fails before the network is even tried
      const rows = [vapid, ...hosts];
      list.replaceChildren(...rows.map((x) => h('li', { class: x.ok ? 'muted' : 'error' }, `${x.ok ? '✓' : '✗'} ${x.message}`)));
      hint.hidden = rows.every((x) => x.ok);
    };
    if (lastCheck) show(lastCheck);
    const button = h('button', { class: 'btn', type: 'button', onclick: async () => {
      button.disabled = true;
      list.replaceChildren(h('li', { class: 'muted' }, t('common.loading')));
      try { lastCheck = await api('POST', '/api/push/check'); show(lastCheck); } catch (e) { list.replaceChildren(h('li', { class: 'error' }, e.message)); }
      button.disabled = false;
    } }, t('notify.check'));
    return h('div', { class: 'stack' }, h('div', { class: 'row' }, button), list, hint);
  }

  draw();
  return [h('div', { class: 'glass card stack' }, h('h2', {}, t('notify.title')), body), quietCard];
}

const when = (iso) => formatDateTime(iso, { dateStyle: 'short', timeStyle: 'short' });

/** Every device that receives notifications, with how the last one went. */
async function devicesList(redraw) {
  let devices;
  try { devices = (await api('GET', '/api/push/devices')).devices; } catch { return h('p', { class: 'muted' }, t('devices.load_failed')); }
  const mine = await thisDeviceFingerprint().catch(() => null);
  if (!devices.length) return h('p', { class: 'muted' }, t('devices.none'));
  return h('div', { class: 'stack' }, h('h3', {}, t('devices.title', { n: devices.length })),
    h('ul', { class: 'devices', 'aria-label': t('devices.label') }, devices.map((d) => h('li', {},
      h('div', {},
        h('strong', {}, d.name), d.fingerprint === mine ? h('span', { class: 'tag' }, t('devices.this')) : null,
        h('p', { class: 'muted' }, t('devices.added', { when: when(d.created_at) })),
        d.last_error ? h('p', { class: 'error' }, t('devices.last_failed', { when: when(d.last_error_at), reason: d.last_error }))
          : d.last_ok_at ? h('p', { class: 'muted' }, t('devices.last_ok', { when: when(d.last_ok_at) }))
            : h('p', { class: 'muted' }, t('devices.never'))),
      h('button', { class: 'btn small danger', type: 'button', onclick: async () => {
        if (!(await confirmDialog(t('devices.remove_confirm', { name: d.name }), t('common.delete')))) return;
        try {
          await api('DELETE', `/api/push/devices/${d.id}`);
          if (d.fingerprint === mine) await disablePush().catch(() => {});
        } catch (e) { toast(e.message, 'error'); }
        redraw();
      } }, t('common.delete'))))));
}

const megabytes = (bytes) => `${fmt(bytes / 1048576, 1)} MB`;
const fileSize = (bytes) => (bytes < 1048576 ? `${fmt(Math.max(bytes / 1024, 1), 0)} kB` : megabytes(bytes));
const seconds = (ms) => fmt(ms / 1000, 1);
const TIMING_KEY = 'pp-restore-timing';
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

const AUTO_EVERY = [[0.5, 'backup.auto_every_05'], [1, 'backup.auto_every_1'], [2, 'backup.auto_every_2'], [7, 'backup.auto_every_7'], [14, 'backup.auto_every_14']];

/** Backup and restore of everything entered (settings, printers, tariffs, packaging, parts, accessories, rolls, calculations).
 *  Both show what they are doing. A restore is a job on the server (`/api/backup/jobs`): once the file is up, leaving the page stops
 *  nothing, and the card picks the job up again when it is shown. *Maak back-up* has the server make the backup and keep it
 *  (`POST /api/backup/auto`); nothing is downloaded. Below, the settings of the automatic backups and the list of every backup on the
 *  server, automatic and made by hand (`/api/backup/auto`, backend/app/auto_backup.py): each one is downloaded as it is, restored through
 *  the same check and job, or deleted after a fresh passkey (or password and code) confirmation bound to that one backup. */
function backupCard() {
  let withFiles = false;
  let running = false;
  const status = h('p', { class: 'status-line', role: 'status' });
  const picker = h('input', { type: 'file', accept: '.zip,.json,application/zip,application/json', hidden: true, 'aria-label': t('backup.restore') });
  const label = h('strong');
  const note = h('p', { class: 'muted' });
  const bar = h('progress', { class: 'op-bar', max: 100 });
  const box = h('div', { class: 'op-progress', role: 'status', hidden: true }, h('div', { class: 'row' }, h('span', { class: 'spinner', 'aria-hidden': 'true' }), label), bar, note);
  const makeButton = h('button', { class: 'btn primary', type: 'button', onclick: () => make() }, t('backup.make'));
  const restoreButton = h('button', { class: 'btn', type: 'button', onclick: () => picker.click() }, t('backup.restore'));
  const outcome = h('span', { role: 'status' });                                         // after the two buttons: Back-up gelukt / mislukt
  const autoBox = h('div', { class: 'stack' }, h('p', { class: 'muted' }, t('common.loading')));

  /** `value` 0-100 fills the bar; null leaves it moving without a figure (the server is busy and cannot say how far it is). */
  function show(text, value = null, detail = '') {
    label.textContent = text;
    note.textContent = detail;
    if (value == null) bar.removeAttribute('value'); else bar.value = Math.max(0, Math.min(100, value));
    box.hidden = false;
  }
  /** One thing at a time: every button of the card, those in the list of automatic backups too. */
  function setRunning(on) {
    running = on;
    for (const button of [makeButton, restoreButton, ...autoBox.querySelectorAll('button')]) button.disabled = on;
  }
  function idle() {
    box.hidden = true;
    setRunning(false);
  }
  function busy() {
    setRunning(true);
    status.textContent = '';
  }

  /** The server makes the backup and keeps it with the others; nothing is downloaded. The list below is where it is downloaded, restored
   *  or deleted. After the buttons: *Back-up gelukt* or *Back-up mislukt*; why it failed (507: a full disk, a folder the server may not
   *  write in) is in the toast and in the label's tooltip. */
  async function make() {
    busy();
    fill(outcome);
    show(withFiles ? t('backup.making_files') : t('backup.making'));                    // the server is putting it together: nothing to count yet
    let reason = null;
    try {
      await api('POST', '/api/backup/auto', { files: withFiles });
    } catch (e) { reason = e.message; toast(reason, 'error'); }
    fill(outcome, h('span', { class: `pill ${reason ? 'error' : 'ok'}`, title: reason || '' }, t(reason ? 'backup.make_failed' : 'backup.make_ok')));
    idle();
    if (!reason) loadAuto();
  }

  async function restore(file) {
    busy();
    let staged;
    const began = performance.now();
    let sentAt = began;
    try {
      show(t('backup.sending'), 0);
      staged = await sendFile('/api/backup/stage', file, {
        onProgress: (sent, total) => show(t('backup.sending'), (sent / total) * 100, t('backup.of', { done: megabytes(sent), total: megabytes(total) })),
        onSent: () => { sentAt = performance.now(); show(t('backup.checking')); },    // all of it is up; the server reads it through before anything is replaced
      });
    } catch (e) { idle(); toast(e.message, 'error'); return; }
    box.hidden = true;
    await confirmAndStart(staged, { up: seconds(sentAt - began), stage: seconds(performance.now() - sentAt), size: megabytes(file.size) });
  }

  /** The owner sees what comes back, and only then is the staged backup restored, as a job on the server. */
  async function confirmAndStart(staged, uploadTimes) {
    const s = staged.summary;
    const when = s.created_at ? formatDateTime(s.created_at, { dateStyle: 'medium', timeStyle: 'short' }) : '?';
    const files = s.files ? t('backup.with_files', { n: s.files }) : '';
    const ok = await confirmDialog(t('backup.confirm', { when, printers: s.printers, tariffs: s.tariffs, packaging: s.packaging, parts: s.parts || 0, accessories: s.accessories || 0, library: s.library || 0,
      spools: s.spools, projects: s.projects, orders: s.orders || 0, customers: s.customers || 0, files }), t('backup.restore_now'));
    if (!ok) { api('DELETE', `/api/backup/stage/${staged.token}`).catch(() => {}); idle(); return; }
    try {
      const { job } = await api('POST', '/api/backup/jobs', { token: staged.token });
      follow(job, uploadTimes);
    } catch (e) { idle(); toast(e.message, 'error'); }
  }

  /** Shows a restore job until it ends. Stops quietly when the card is gone: the job does not depend on it. */
  async function follow(job, uploadTimes) {
    busy();
    while (job.status === 'running') {
      if (!box.isConnected) return;
      const counting = job.steps > 0;
      show(job.phase === 'replacing' ? t('backup.replacing') : t('backup.verifying'), counting ? (job.step / job.steps) * 100 : null,
        [counting ? t('backup.step_files', { n: job.step, total: job.steps }) : '', t('backup.background')].filter(Boolean).join(' · '));
      await sleep(1000);
      try { job = (await api('GET', '/api/backup/jobs/latest')).job || { status: 'gone' }; } catch { /* a dropped connection does not stop the restore: ask again */ }
    }
    if (!box.isConnected) return;
    idle();
    if (job.status === 'gone') return;
    try { await api('DELETE', `/api/backup/jobs/${job.id}`); } catch { return; }           // seen: not shown again (and no reload loop if this fails)
    if (job.status === 'done') {
      toast(t('backup.restored'));
      try {                                                                             // where the time went, shown again after the reload
        const server = t('backup.timing_server', { check: seconds((job.checking_seconds || 0) * 1000), replace: seconds((job.replacing_seconds || 0) * 1000) });
        sessionStorage.setItem(TIMING_KEY, uploadTimes ? `${t('backup.timing_upload', uploadTimes)} ${server}` : server);
      } catch { /* no storage: the restore is done all the same */ }
      setTimeout(() => window.location.reload(), 600);                                  // settings and language may have changed
    } else {
      status.textContent = job.message || t('api.error_status', { status: 500 });
      toast(status.textContent, 'error');
    }
  }

  try {
    const timing = sessionStorage.getItem(TIMING_KEY);
    if (timing) { status.textContent = `${t('backup.restored')} ${timing}`; sessionStorage.removeItem(TIMING_KEY); }
  } catch { /* nothing to show */ }
  // --- the backups on the server: the progress of an action on one of them is shown in the same place as the rest, brought into view

  const moment = (iso) => formatDateTime(iso, { dateStyle: 'medium', timeStyle: 'short' });

  async function downloadAuto(backup) {
    busy();
    show(t('backup.receiving'), 0);
    box.scrollIntoView({ block: 'nearest' });
    try {
      const { blob, name } = await downloadFile(`/api/backup/auto/${encodeURIComponent(backup.name)}`, {
        onProgress: (got, total) => show(t('backup.receiving'), total ? (got / total) * 100 : null, total ? t('backup.of', { done: megabytes(got), total: megabytes(total) }) : megabytes(got)),
      });
      saveBlob(blob, name);
      status.textContent = t('backup.downloaded', { name });
    } catch (e) { toast(e.message, 'error'); }
    idle();
  }

  async function restoreAuto(backup) {
    busy();
    show(t('backup.checking'));                                                         // the server copies and reads it through: nothing to count
    box.scrollIntoView({ block: 'nearest' });
    let staged;
    try { staged = await api('POST', `/api/backup/auto/${encodeURIComponent(backup.name)}/stage`); } catch (e) { idle(); toast(e.message, 'error'); return; }
    box.hidden = true;
    await confirmAndStart(staged);
  }

  /** Only with a fresh confirmation that it is this person, bound on the server to this one backup: a passkey, or the password and a code. */
  async function removeKept(backup) {
    const when = moment(backup.created_at);
    const proof = await confirmIdentity({ action: 'backup-delete', target: backup.name, title: t('backup.delete_title'),
      message: t('backup.delete_msg', { when }), confirmLabel: t('common.delete') });
    if (!proof) return;                                                                 // cancelled: nothing changes
    busy();
    try {
      await api('DELETE', `/api/backup/auto/${encodeURIComponent(backup.name)}`, proof);
      toast(t('backup.deleted', { when }));
    } catch (e) { toast(e.message, 'error'); }
    idle();
    loadAuto();
  }

  const iconButton = (name, label, onclick, extra = '') => h('button', { class: `btn small icon-only${extra}`, type: 'button', disabled: running,
    title: label, 'aria-label': label, onclick }, icon(name));

  /** Switch, how often, how many to keep: saved at once; the list below follows (a lower number removes the surplus on the spot). */
  function autoSettings(state) {
    const chosen = state.settings;
    const save = async (change) => {
      try { await api('PUT', '/api/backup/auto', change); } catch (e) { toast(e.message, 'error'); }
      loadAuto();
    };
    const every = h('select', { disabled: !chosen.enabled, onchange: (e) => save({ every_days: Number(e.target.value) }) },
      AUTO_EVERY.map(([days, key]) => h('option', { value: String(days), selected: chosen.every_days === days }, t(key))));
    const keep = numberInput(chosen.keep, () => {}, { inputmode: 'numeric', disabled: !chosen.enabled, onchange: (e) => {
      const text = e.target.value.trim();
      const n = /^\d+$/.test(text) ? Number(text) : NaN;
      if (!(n >= 0 && n <= state.options.max_keep)) { toast(t('backup.auto_keep_invalid', { max: state.options.max_keep }), 'error'); e.target.value = String(chosen.keep); return; }
      if (n !== chosen.keep) save({ keep: n });
    } });
    return h('div', { class: 'stack' },
      switchRow(t('backup.auto_enabled'), t('backup.auto_enabled_hint'), chosen.enabled, (on) => save({ enabled: on })),
      field(t('backup.auto_every'), every),
      field(t('backup.auto_keep'), keep, t('backup.auto_keep_hint', { max: state.options.max_keep })));
  }

  async function loadAuto() {
    let state;
    try { state = await api('GET', '/api/backup/auto'); } catch (e) { fill(autoBox, h('p', { class: 'error' }, e.message)); return; }
    const on = state.settings.enabled && state.settings.keep > 0;
    const due = on && new Date(state.next_at) <= new Date();
    fill(autoBox,
      autoSettings(state),
      state.error ? h('div', { class: 'notice danger', role: 'alert' }, h('p', {}, `${t('backup.auto_failed_at', { when: moment(state.error.at) })} ${state.error.message}`)) : null,
      h('p', { class: 'status-line' }, !on ? t(state.settings.keep === 0 ? 'backup.auto_next_none' : 'backup.auto_next_off') : due ? t('backup.auto_next_soon') : t('backup.auto_next', { when: moment(state.next_at) })),
      h('h3', {}, t('backup.kept_title')),
      h('p', { class: 'muted' }, t('backup.kept_intro')),
      state.backups.length
        ? h('ul', { class: 'plain-list' }, state.backups.map((backup) => {
          const when = moment(backup.created_at);
          const facts = [t(backup.kind === 'manual' ? 'backup.kind_manual' : 'backup.kind_auto'), fileSize(backup.size), backup.with_files ? null : t('backup.without_files')];
          return h('li', { class: 'list-row' },
            h('div', {}, h('strong', {}, when), h('p', { class: 'muted' }, facts.filter(Boolean).join(' · '))),
            h('div', { class: 'row' },
              iconButton('download', t('backup.download_named', { when }), () => downloadAuto(backup)),
              iconButton('restore', t('backup.restore_named', { when }), () => restoreAuto(backup)),
              iconButton('trash', t('backup.delete_named', { when }), () => removeKept(backup), ' danger')));
        }))
        : h('p', { class: 'muted' }, t('backup.kept_none')));
  }

  picker.addEventListener('change', () => { const file = picker.files[0]; picker.value = ''; if (file) restore(file); });
  api('GET', '/api/backup/jobs/latest').then(({ job }) => { if (job) follow(job); }).catch(() => {});      // a restore started before the page was left
  loadAuto();
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('backup.title')),
    h('p', { class: 'muted' }, t('backup.intro')),
    h('label', { class: 'check' }, h('input', { type: 'checkbox', class: 'toggle', role: 'switch', onchange: (e) => { withFiles = e.target.checked; } }), t('backup.files')),
    h('p', { class: 'hint' }, t('backup.files_hint')),
    h('div', { class: 'row' }, makeButton, restoreButton, outcome, picker),
    box,
    status,
    h('h3', {}, t('backup.auto_title')),
    h('p', { class: 'muted' }, t('backup.auto_intro')),
    autoBox,
    h('p', { class: 'muted' }, t('backup.not_included')));
}

const RESET_WORD = 'RESET';                  // typed by the owner; backend/app/system.py (CONFIRM_WORD) must hold the same word (test_system.py)

/** Settings -> Systeem -> Opruimen: back to factory settings (App-Guidance shared/guidelines/factory-reset.md). The button opens the warning,
 *  then the word to type; pressing the red button asks one last question and only then for the proof that it is the owner (a passkey, or the
 *  password plus a code). Everything is deleted, the owner's own passkeys too, and the app is set up again from the start. No restart is
 *  needed: all state lives in the database and the uploads folder. */
function resetCard() {
  const word = h('input', { type: 'text', autocomplete: 'off', autocapitalize: 'characters', spellcheck: false,
    oninput: () => { erase.disabled = busy || word.value !== RESET_WORD; } });
  const status = h('p', { class: 'status-line', role: 'status', hidden: true });
  let busy = false;
  const setBusy = (on) => {
    busy = on;
    word.disabled = cancel.disabled = on;
    erase.disabled = on || word.value !== RESET_WORD;
    status.textContent = on ? t('reset.busy') : '';
    status.hidden = !on;
  };
  const close = () => { word.value = ''; erase.disabled = true; form.hidden = true; open.hidden = false; };
  async function reset() {
    if (word.value !== RESET_WORD) return;
    if (!(await confirmDialog(t('reset.last_warning'), t('reset.now')))) return;
    const proof = await confirmIdentity({ action: 'factory-reset', title: t('reset.confirm_title'), message: t('reset.confirm_msg'), confirmLabel: t('reset.now') });
    if (!proof) return;                                                                    // cancelled: the form stays usable
    setBusy(true);
    try {
      await api('POST', '/api/system/reset', { confirm: word.value, ...proof });
    } catch (e) { setBusy(false); toast(e.message, 'error'); return; }
    try { localStorage.removeItem('pp-prefs'); } catch { /* private mode */ }               // the look of the old account must not be the look of the new one
    await forgetPush().catch(() => {});
    history.replaceState(null, '', window.location.pathname);                              // not back on the settings page afterwards
    window.location.reload();                                                               // the server now says "not set up": the welcome screen follows
  }
  const erase = h('button', { class: 'btn danger', type: 'button', id: 'factory-reset', disabled: true, onclick: reset }, t('reset.now'));
  const cancel = h('button', { class: 'btn', type: 'button', onclick: close }, t('common.cancel'));
  const open = h('button', { class: 'btn danger', type: 'button', onclick: () => { form.hidden = false; open.hidden = true; word.focus(); } }, t('reset.button'));
  const form = h('div', { class: 'stack', hidden: true },
    h('div', { class: 'notice danger', role: 'alert' }, h('p', {}, h('strong', {}, t('reset.warn_title'))),
      h('ul', {}, ['reset.warn_data', 'reset.warn_own', 'reset.warn_after'].map((key) => h('li', {}, t(key))))),
    h('p', { class: 'muted' }, t('reset.warn_stays'), ' ', t('reset.backup_first')),
    field(t('reset.word_label', { word: RESET_WORD }), word, t('reset.proof_hint')),
    h('div', { class: 'row' }, erase, cancel),
    status);
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('cleanup.title')), h('p', { class: 'muted' }, t('cleanup.intro')),
    h('h3', {}, t('reset.title')), h('p', { class: 'muted' }, t('reset.intro')),
    h('div', { class: 'row' }, open), form);
}

// The company details that go on an invoice. Each field is saved when it is left; `ctx.prefs` is read at that moment, never copied.
const COMPANY_TEXT = [['name', 'company.name'], ['address', 'company.address'], ['postal_code', 'company.postal_code'], ['city', 'company.city'],
  ['country', 'company.country'], ['email', 'company.email'], ['phone', 'company.phone'], ['website', 'company.website'], ['kvk', 'company.kvk'],
  ['vat_id', 'company.vat_id'], ['iban', 'company.iban'], ['bic', 'company.bic']];

function companyCard(ctx) {
  const current = () => ({ payment_days: 14, invoice_language: 'nl', invoice_paper: 'a4', ...(ctx.prefs.business || {}) });
  const save = async (key, el, value) => {
    if (!(await ctx.setPrefs({ business: { ...current(), [key]: value } }))) el.value = current()[key] ?? '';      // refused: show what is saved
  };
  const text = ([key, label], attrs = {}) => {
    const input = h('input', { type: 'text', value: current()[key] ?? '', autocomplete: 'off', ...attrs, onchange: () => save(key, input, input.value.trim()) });
    return field(t(label), input);
  };
  const days = h('input', { type: 'text', inputmode: 'numeric', value: current().payment_days, autocomplete: 'off',
    onchange: () => save('payment_days', days, /^\d+$/.test(days.value.trim()) ? Number(days.value.trim()) : days.value.trim()) });
  const language = h('select', { onchange: () => save('invoice_language', language, language.value) },
    [['nl', 'Nederlands'], ['en', 'English']].map(([v, l]) => h('option', { value: v, selected: current().invoice_language === v }, l)));
  const paper = h('select', { onchange: () => save('invoice_paper', paper, paper.value) },
    [['a4', 'A4'], ['letter', 'Letter']].map(([v, l]) => h('option', { value: v, selected: current().invoice_paper === v }, l)));
  const numberFormat = h('input', { type: 'text', maxlength: 40, value: current().invoice_number_format || '{JJJJ}-{NNNN}', autocomplete: 'off', spellcheck: false,
    onchange: () => save('invoice_number_format', numberFormat, numberFormat.value.trim()) });
  const note = h('textarea', { rows: 3, maxlength: 500, onchange: () => save('note', note, note.value.trim()) }, current().note || '');
  const by = Object.fromEntries(COMPANY_TEXT.map((f) => [f[0], f]));
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('company.title')), h('p', { class: 'muted' }, t('company.hint')),
    text(by.name), text(by.address),
    h('div', { class: 'two' }, text(by.postal_code), text(by.city)),
    text(by.country),
    h('div', { class: 'two even' }, text(by.email, { type: 'email', inputmode: 'email' }), text(by.phone, { type: 'tel', inputmode: 'tel' })),
    text(by.website, { inputmode: 'url' }),
    h('div', { class: 'two even' }, text(by.kvk), text(by.vat_id)),
    h('div', { class: 'two' }, text(by.iban), text(by.bic)),
    h('div', { class: 'two even' }, field(t('company.payment_days'), days), field(t('company.language'), language)),
    field(t('company.paper'), paper, t('company.paper_hint')),
    field(t('company.number_format'), numberFormat, t('company.number_format_hint')),
    field(t('company.note'), note, t('company.note_hint')));
}

// The QR code under the invoice: on or off, and what it holds: the SEPA transfer (the default) or an own payment link with the invoice filled in.
function qrCard(ctx) {
  const current = () => ({ payment_days: 14, invoice_language: 'nl', invoice_paper: 'a4', ...(ctx.prefs.business || {}) });
  const link = h('input', { type: 'url', maxlength: 500, inputmode: 'url', autocomplete: 'off', spellcheck: false, placeholder: t('company.qr_link_ph'),
    value: current().invoice_qr_link || '', disabled: current().invoice_qr === false,
    onchange: async () => {
      if (!(await ctx.setPrefs({ business: { ...current(), invoice_qr_link: link.value.trim() } }))) link.value = current().invoice_qr_link || '';      // refused: show what is saved
    } });
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('company.qr_title')),
    switchRow(t('company.qr'), t('company.qr_hint'), current().invoice_qr !== false, async (on) => {
      await ctx.setPrefs({ business: { ...current(), invoice_qr: on } });
      link.disabled = !on;
    }),
    field(t('company.qr_link'), link, t('company.qr_link_hint')));
}

// The logo at the top left of the invoice (and where a Word template says {{logo}}): one PNG or JPEG.
function invoiceLogoCard() {
  const body = h('div', { class: 'stack' }, h('p', { class: 'muted' }, t('common.loading')));
  let lastError = '';
  async function draw() {
    let info;
    try { info = await api('GET', '/api/invoice-logo'); } catch (e) { body.replaceChildren(h('p', { class: 'error' }, e.message)); return; }
    const logo = info.logo;
    const file = h('input', { type: 'file', accept: 'image/png,image/jpeg', 'aria-label': t('logo.choose'), onchange: async () => {
      const chosen = file.files[0];
      if (!chosen) return;
      const form = new FormData();
      form.append('file', chosen);
      try { await upload('/api/invoice-logo', form); lastError = ''; toast(t('logo.saved')); } catch (e) { lastError = e.message; }
      draw();
    } });
    fill(body,
      h('p', { class: 'muted' }, t('logo.intro')),
      logo ? h('div', { class: 'list-row' },
        h('img', { class: 'logo-preview', src: `/api/invoice-logo/file?v=${encodeURIComponent(logo.uploaded_at)}`, alt: t('logo.alt') }),
        h('div', { class: 'row' }, h('button', { class: 'btn small danger', type: 'button', onclick: async () => {
          if (!(await confirmDialog(t('logo.remove_confirm'), t('common.delete')))) return;
          try { await api('DELETE', '/api/invoice-logo'); lastError = ''; draw(); } catch (e) { toast(e.message, 'error'); }
        } }, t('common.delete'))))
        : h('p', { class: 'muted' }, t('logo.none')),
      field(logo ? t('logo.replace') : t('logo.choose'), file, t('logo.file_hint')),
      h('p', { class: 'error', role: 'alert', hidden: !lastError }, lastError));
  }
  draw();
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('logo.title')), body);
}

// The invoice template: a Word file with {{placeholders}} or a PDF used as letter paper. The invoice is made from it (or, without one,
// from the built-in layout) when an order asks for it.
function invoiceTemplateCard() {
  const body = h('div', { class: 'stack' }, h('p', { class: 'muted' }, t('common.loading')));
  let lastError = '';

  async function draw() {
    let info;
    try { info = await api('GET', '/api/invoice-template'); } catch (e) { body.replaceChildren(h('p', { class: 'error' }, e.message)); return; }
    const tpl = info.template;
    const top = h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', value: tpl ? tpl.margin_top_mm : info.defaults.margin_top_mm });
    const bottom = h('input', { type: 'text', inputmode: 'numeric', autocomplete: 'off', value: tpl ? tpl.margin_bottom_mm : info.defaults.margin_bottom_mm });
    const status = h('p', { class: 'error', role: 'alert', hidden: !lastError }, lastError);
    const file = h('input', { type: 'file', accept: '.docx,.pdf', 'aria-label': t('invoice_tpl.choose'), onchange: async () => {
      const chosen = file.files[0];
      if (!chosen) return;
      const form = new FormData();
      form.append('file', chosen);
      form.append('margin_top_mm', top.value.trim());
      form.append('margin_bottom_mm', bottom.value.trim());
      try { await upload('/api/invoice-template', form); lastError = ''; toast(t('invoice_tpl.saved')); } catch (e) { lastError = e.message; }
      draw();
    } });
    const margins = h('div', { class: 'two even' }, field(t('invoice_tpl.margin_top'), top), field(t('invoice_tpl.margin_bottom'), bottom));
    const download = async (path) => {
      try { const { blob, name } = await downloadFile(path); saveBlob(blob, name); } catch (e) { toast(e.message, 'error'); }
    };
    fill(body,
      tpl ? h('div', { class: 'list-row' },
        h('div', {}, h('strong', {}, tpl.filename), h('p', { class: 'muted' }, `${tpl.kind === 'docx' ? t('invoice_tpl.word') : t('invoice_tpl.pdf')} · ${formatDate(tpl.uploaded_at, { dateStyle: 'medium' })}`)),
        h('div', { class: 'row' },
          h('button', { class: 'btn small', type: 'button', onclick: () => download('/api/invoice-template/download') }, t('invoice_tpl.download')),
          h('button', { class: 'btn small danger', type: 'button', onclick: async () => {
            if (!(await confirmDialog(t('invoice_tpl.remove_confirm'), t('common.delete')))) return;
            try { await api('DELETE', '/api/invoice-template'); lastError = ''; draw(); } catch (e) { toast(e.message, 'error'); }
          } }, t('common.delete'))))
        : h('p', { class: 'muted' }, t('invoice_tpl.none')),
      h('p', {}, t('invoice_tpl.intro_word')), h('p', {}, t('invoice_tpl.intro_pdf')),
      h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button', onclick: () => download('/api/invoice-template/sample') }, t('invoice_tpl.sample'))),
      field(tpl ? t('invoice_tpl.replace') : t('invoice_tpl.choose'), file, t('invoice_tpl.file_hint')),
      margins, h('p', { class: 'hint' }, t('invoice_tpl.margin_hint')),
      ...(tpl && tpl.kind === 'pdf' ? [h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button', onclick: async () => {
        try {
          await api('PATCH', '/api/invoice-template', { margin_top_mm: top.value.trim(), margin_bottom_mm: bottom.value.trim() });
          lastError = ''; toast(t('common.saved')); draw();
        } catch (e) { toast(e.message, 'error'); }
      } }, t('invoice_tpl.save_margins')))] : []),                       // not `null`: replaceChildren would write the word "null"
      status,
      h('details', {}, h('summary', {}, t('invoice_tpl.fields')),
        h('p', { class: 'muted' }, t('invoice_tpl.fields_hint')),
        h('p', {}, h('code', {}, info.placeholders.map((name) => `{{${name}}}`).join('  ')))));
  }
  draw();
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('invoice_tpl.title')), body);
}

// The label templates (Settings -> Labels): each is a name for one choice of sheet (where the labels sit on the paper), layout (what a label looks like) and
// fields (what is printed on it besides the customer's address, which is always there). An order picks one of them and gets a PDF with one label on the
// sheet. The sheets, layouts and fields on offer, with their names, come from the server (`GET /api/labels/options`): a new one there appears in this card
// without a change here. The list is saved whole with every change (`label_templates` in the business's preferences); `ctx.prefs` is read when it is
// needed, never copied.
function labelTemplatesCard(ctx) {
  const body = h('div', { class: 'stack' }, h('p', { class: 'muted' }, t('common.loading')));
  let options = null;
  const templates = () => ctx.prefs.label_templates || [];
  const save = async (next) => { await ctx.setPrefs({ label_templates: next }); draw(); };         // refused: setPrefs shows why and gives the old list back
  const change = (index, key, value) => save(templates().map((tpl, i) => (i === index ? { ...tpl, [key]: value } : tpl)));
  // a field a template does not mention is on (a template from before the field existed)
  const setField = (index, field, on) => save(templates().map((tpl, i) => (i === index ? { ...tpl, fields: { ...(tpl.fields || {}), [field]: on } } : tpl)));
  const pick = (items, current, onPick, label) => h('select', { 'aria-label': label, onchange: (e) => onPick(e.target.value) },
    items.map((item) => h('option', { value: item.id, selected: item.id === current }, item.name)));

  function draw() {
    const list = templates();
    const full = list.length >= options.max_templates;
    fill(body,
      h('p', { class: 'muted' }, t('label.intro')),
      list.length ? null : h('p', { class: 'muted' }, t('label.none')),
      ...list.map((tpl, index) => {
        const name = h('input', { type: 'text', maxlength: options.max_name, value: tpl.name, autocomplete: 'off', onchange: () => change(index, 'name', name.value.trim()) });
        return h('div', { class: 'label-template' },
          h('div', { class: 'label-template-head' },
            field(t('label.name'), name),
            field(t('label.format'), pick(options.formats, tpl.format, (v) => change(index, 'format', v), t('label.format'))),
            field(t('label.layout'), pick(options.layouts, tpl.layout, (v) => change(index, 'layout', v), t('label.layout'))),
            h('button', { class: 'btn small danger', type: 'button', 'aria-label': t('label.remove', { name: tpl.name }), onclick: async () => {
              if (!(await confirmDialog(t('label.remove_confirm', { name: tpl.name }), t('common.delete')))) return;
              save(templates().filter((_, i) => i !== index));
            } }, icon('trash'))),
          h('fieldset', { class: 'label-fields' }, h('legend', {}, t('label.fields')),
            ...options.fields.map((item) => {
              const box = h('input', { type: 'checkbox', checked: !tpl.fields || tpl.fields[item.id] !== false, onchange: () => setField(index, item.id, box.checked) });
              return h('label', { class: 'check tool-check' }, box, item.name);
            }),
            h('p', { class: 'hint' }, t('label.fields_hint'))));
      }),
      h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button', id: 'add-label-template', disabled: full,
        onclick: () => save([...templates(), { name: t('label.new_name'), format: options.formats[0].id, layout: options.layouts[0].id }]) },     // no id: the server gives it one
        icon('plus'), h('span', {}, t('label.add')))),
      full ? h('p', { class: 'hint' }, t('label.max', { max: options.max_templates })) : null);
  }
  api('GET', '/api/labels/options').then((found) => { options = found; draw(); })
    .catch((e) => body.replaceChildren(h('p', { class: 'error' }, e.message)));
  return h('div', { class: 'glass card stack' }, h('h2', {}, t('label.title')), body);
}

// --- About: what runs, how healthy the database is, how the app is connected to it (administrators; /api/about) -----------------------------------

// Each check of the health list: its label and the sentence for every state it can have. The server sends facts, these are the words.
const HEALTH_CHECKS = {
  reachable: { label: 'about.chk_reachable', ok: 'about.chk_reachable_ok', error: 'about.chk_reachable_error' },
  write_lock: { label: 'about.chk_write_lock', ok: 'about.chk_write_lock_ok', warn: 'about.chk_write_lock_warn' },
  journal: { label: 'about.chk_journal', ok: 'about.chk_journal_ok', warn: 'about.chk_journal_warn' },
  foreign_keys: { label: 'about.chk_foreign_keys', ok: 'about.chk_foreign_keys_ok', error: 'about.chk_foreign_keys_error' },
  schema: { label: 'about.chk_schema', ok: 'about.chk_schema_ok', warn: 'about.chk_schema_warn', error: 'about.chk_schema_error' },
  filesystem: { label: 'about.chk_filesystem', ok: 'about.chk_filesystem_ok', warn: 'about.chk_filesystem_warn' },
  disk_space: { label: 'about.chk_disk_space', ok: 'about.chk_disk_space_ok', warn: 'about.chk_disk_space_warn' },
  wal_size: { label: 'about.chk_wal_size', ok: 'about.chk_wal_size_ok', warn: 'about.chk_wal_size_warn' },
  auto_backup: { label: 'about.chk_auto_backup', ok: 'about.chk_auto_backup_ok', off: 'about.chk_auto_backup_off', warn: 'about.chk_auto_backup_warn' },
};
const HEALTH_STATE = { ok: 'about.state_ok', warn: 'about.state_warn', error: 'about.state_error' };
const HEALTH_TITLE = { ok: 'about.health_ok', warn: 'about.health_warn', error: 'about.health_error' };
const SYNC_MODES = ['about.sync_0', 'about.sync_1', 'about.sync_2', 'about.sync_3'];     // SQLite's PRAGMA synchronous: 0 off, 1 normal, 2 full, 3 extra
const FEATURES = [['push', 'about.feature_push'], ['ai_images', 'about.feature_ai_images'], ['spoolman', 'about.feature_spoolman'], ['update_check', 'about.feature_update_check']];

const size = (bytes) => (bytes >= 1073741824 ? `${fmt(bytes / 1073741824, 1)} GB` : bytes >= 1048576 ? `${fmt(bytes / 1048576, 1)} MB` : bytes >= 1024 ? `${fmt(bytes / 1024, 1)} KB` : `${bytes} B`);
const duration = (seconds) => {
  const days = Math.floor(seconds / 86400), hours = Math.floor((seconds % 86400) / 3600), minutes = Math.floor((seconds % 3600) / 60);
  return days ? `${t('about.dur_days', { n: days })} ${t('about.dur_hours', { n: hours })}` : hours ? `${t('about.dur_hours', { n: hours })} ${t('about.dur_minutes', { n: minutes })}` : t('about.dur_minutes', { n: minutes });
};
const pill = (state) => h('span', { class: `pill ${state}` }, t(HEALTH_STATE[state]));
const kv = (label, value) => h('div', { class: 'kv' }, h('span', { class: 'muted' }, label), h('strong', {}, value));

// The age of a backup in words, from whole days.
const ago = (days) => (days === 0 ? t('about.ago_today') : days === 1 ? t('about.ago_yesterday') : t('about.ago_days', { n: days }));

// Plain text for a bug report: fixed English keys, nothing secret (the address of the old PostgreSQL has no login, and there is no key or password to leave out).
function diagnosisText(data, deep) {
  const { app, health, link, database, backups } = data;
  const update = releaseStatus();
  const lines = [
    '3D Print Pricing diagnostics',
    `version: v${app.version} (commit ${app.commit}, ${app.channel})`,
    `started: ${app.started_at} (up ${app.uptime_seconds} s)`,
    `python: ${app.python}, flask: ${app.flask}, sqlite: ${database?.version || '?'}`,
    `features: ${Object.entries(app.features).map(([k, v]) => `${k}=${v}`).join(', ')}`,
    `health: ${health.state}`,
    ...health.checks.map((c) => `check.${c.key}: ${c.state}${c.value !== undefined && c.value !== null ? ` (${c.value})` : ''}${c.detail ? ` ${c.detail}` : ''}`),
  ];
  if (link) {
    lines.push(`database.path: ${link.path}`,
      `database.size_bytes: ${database.size_bytes} (wal ${database.wal_bytes}, free on disk ${database.free_bytes})`,
      `database.journal_mode: ${link.journal_mode}, synchronous: ${link.synchronous}, foreign_keys: ${link.foreign_keys}, busy_timeout_ms: ${link.busy_timeout_ms}`,
      `database.filesystem: ${link.filesystem || '?'}${link.network_filesystem ? ' (network or FUSE)' : ''}`,
      `database.pages: ${database.page_count} x ${database.page_size} bytes, ${database.free_pages} free`,
      `database.migrations: ${database.migrations.applied.length} applied, pending [${database.migrations.pending}], changed [${database.migrations.changed}], unknown [${database.migrations.unknown}]`,
      `database.rows: ${Object.entries(database.rows).map(([k, v]) => `${k}=${v}`).join(', ')}`,
      `worker: pid ${link.worker_pid} of ${link.workers || '?'}`,
      `legacy_postgres: ${link.legacy.state}${link.legacy.address ? ` ${link.legacy.address}` : ''}${link.legacy.imported_at ? `, imported ${link.legacy.imported_at}` : ''}${link.legacy.old_data_folder ? ', old postgres/ folder present' : ''}`);
  }
  lines.push(`backup.newest: ${backups.newest_at || 'none'}${backups.age_days !== null ? ` (${backups.age_days} days)` : ''}, copies: ${backups.copies.count}, automatic: ${backups.automatic?.count ?? 0}${backups.downloaded ? `, downloaded: ${backups.downloaded.at}` : ''}`);
  if (update) lines.push(`update: installed ${update.current ? `v${update.current}` : '?'}, latest ${update.latest ? `v${update.latest}` : '?'}, available ${!!update.available}${update.error ? `, error ${update.error}` : ''}`);
  if (deep && !deep.failed) lines.push(`deep_check: ${deep.ok ? 'ok' : 'problem'} (${deep.seconds} s) ${deep.quick_check.join('; ')}${deep.foreign_key_violations.length ? ` foreign_keys: ${deep.foreign_key_violations.map((v) => `${v.table}->${v.parent}`).join(', ')}` : ''}`);
  return lines.join('\n');
}

// The clipboard where the browser allows it, a hidden text field otherwise (an http address on a home network has no navigator.clipboard).
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch { /* fall through */ }
  const field = h('textarea', { style: 'position:fixed;opacity:0;pointer-events:none', 'aria-hidden': 'true', readonly: '' }, text);
  document.body.append(field);
  field.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch { ok = false; }
  field.remove();
  return ok;
}

// The first letter in capitals: `ago()` is written for the middle of a sentence, the summary shows it on its own.
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

/** The cards that read `/api/about`. `over`: the summary, the update check and the app; `systeem`: the health of the database and the
 *  connection to it. Only the part that is open is built, so the page loads `/api/about` once. */
function aboutCards(part) {
  const summary = h('dl', { class: 'glass card about-summary' });
  const app = h('div', { class: 'glass card stack about' });
  const health = h('div', { class: 'glass card stack about' });
  const link = h('div', { class: 'glass card stack about' });
  let data = null, deep = null, busy = false, manual = '';

  const checkText = (c) => {
    const entry = HEALTH_CHECKS[c.key];
    const params = { ms: c.value, mode: c.value, fs: c.value || '?', size: size(Number(c.value) || 0), reason: c.detail || '' };
    const key = c.value === 'off' && entry?.off ? entry.off : entry?.[c.state];                  // switched off is a state of its own, not a problem
    return key ? t(key, params) : '';
  };
  const backupText = () => {
    const b = data.backups;
    if (b.newest_at === null) return t('about.backup_none');
    const fromApp = b.downloaded && b.downloaded.at === b.newest_at;
    const automatic = b.automatic?.latest && b.automatic.latest.at === b.newest_at;
    const source = fromApp ? t(b.downloaded.with_files ? 'about.backup_src_app_files' : 'about.backup_src_app')
      : automatic ? t('about.backup_src_auto') : t('about.backup_src_copy', { name: b.copies.latest?.name || '' });
    return `${ago(b.age_days)} (${source})`;
  };

  // Four labelled facts, each with the page that has the details: the version, the database (Systeem), the last backup (Back-up), updates (below).
  function drawSummary() {
    const update = releaseStatus();
    const b = data.backups;
    const item = (label, value) => h('div', { class: 'about-sum-item' }, h('dt', { class: 'muted' }, label), h('dd', {}, value));
    const updateText = update?.available ? t('about.sum_update', { latest: `v${update.latest}` }) : update?.latest ? t('about.sum_current') : null;
    fill(summary,
      item(t('about.sum_version'), h('strong', {}, `v${data.app.version}`)),
      item(t('about.sum_health'), h('a', { href: '#/instellingen/systeem', class: `pill big ${data.health.state}` }, t(HEALTH_TITLE[data.health.state]))),
      item(t('about.sum_backup'), h('a', { href: '#/instellingen/backup', class: b.old ? 'about-flag' : '' },
        b.newest_at === null ? t('about.sum_backup_none') : capital(ago(b.age_days)))),
      updateText ? item(t('about.sum_updates'), h('span', { class: update.available ? 'about-flag' : '' }, updateText)) : null);
  }

  function drawApp() {
    const a = data.app;
    fill(app, h('h2', {}, t('about.app_title')), h('p', { class: 'muted' }, t('about.app_intro')),
      kv(t('about.name'), a.name),
      kv(t('about.version'), `v${a.version}`),
      kv(t('about.commit'), a.commit),
      kv(t('about.channel'), t(a.channel === 'beta' ? 'about.channel_beta' : 'about.channel_stable')),
      kv(t('about.started'), when(a.started_at)),
      kv(t('about.uptime'), duration(a.uptime_seconds)),
      kv(t('about.python'), a.python),
      kv(t('about.flask'), a.flask),
      kv(t('about.features'), FEATURES.map(([key, label]) => `${t(label)}: ${t(a.features[key] ? 'about.on' : 'about.off')}`).join(' · ')),
      h('div', { class: 'row' }, h('a', { class: 'btn', href: a.repository, target: '_blank', rel: 'noopener noreferrer' }, t('about.repo'))));
  }

  function drawHealth() {
    const state = data.health.state;
    const result = deep && (deep.failed
      ? h('div', { class: 'notice error', role: 'alert' }, h('p', {}, t('about.deep_failed')))
      : h('div', { class: `notice ${deep.ok ? 'ok' : 'error'}`, role: deep.ok ? 'status' : 'alert' },
        h('p', {}, deep.ok ? t('about.deep_ok', { seconds: deep.seconds }) : t('about.deep_bad', { seconds: deep.seconds })),
        deep.ok ? null : h('ul', {}, [...deep.quick_check.map((line) => h('li', {}, line)),
          ...deep.foreign_key_violations.map((v) => h('li', {}, t('about.deep_fk', { table: v.table, parent: v.parent })))])));
    fill(health, h('div', { class: 'about-head' }, h('h2', {}, t('about.health_title')), h('span', { class: `pill big ${state}` }, t(HEALTH_TITLE[state]))),
      h('p', { class: 'muted' }, t('about.health_intro')),
      h('ul', { class: 'plain-list health-list' }, data.health.checks.map((c) => h('li', { class: 'health-row' },
        h('div', {}, h('strong', {}, t(HEALTH_CHECKS[c.key]?.label || 'about.state_error')), h('p', { class: 'muted' }, checkText(c))), pill(c.state)))),
      result,
      h('div', { class: 'row' },
        h('button', { class: 'btn primary', type: 'button', disabled: busy, onclick: runDeep }, busy ? t('about.deep_running') : t('about.deep_button')),
        h('button', { class: 'btn', type: 'button', disabled: busy, onclick: load }, t('about.refresh')),
        h('button', { class: 'btn', type: 'button', onclick: copyDiagnosis }, t('about.copy'))),
      h('p', { class: 'hint' }, t('about.copy_hint')),
      manual ? h('textarea', { class: 'about-manual', readonly: '', rows: 10, 'aria-label': t('about.copy'), onfocus: (e) => e.target.select() }, manual) : null);
  }

  function drawLink() {
    const l = data.link, d = data.database, b = data.backups;
    if (!l) { fill(link, h('h2', {}, t('about.link_title')), h('p', { class: 'muted' }, d.path)); return; }
    const old = l.legacy;
    const legacyText = old.state === 'imported'
      ? t(old.address ? 'about.legacy_imported' : 'about.legacy_imported_alone', { when: old.imported_at ? when(old.imported_at.replace(' ', 'T') + 'Z') : '?', address: old.address })
      : old.state === 'unused' ? t('about.legacy_unused', { address: old.address }) : t('about.legacy_none');
    fill(link, h('h2', {}, t('about.link_title')), h('p', { class: 'muted' }, t('about.link_intro')),
      kv(t('about.engine'), `${d.engine} ${d.version}`),
      kv(t('about.file'), l.path),
      kv(t('about.size'), size(d.size_bytes)),
      kv(t('about.mode'), l.journal_mode.toUpperCase()),
      kv(t('about.filesystem'), l.filesystem || '?'),
      kv(t('about.backup'), backupText()),
      b.old ? h('div', { class: 'notice warn', role: 'status' }, h('p', {}, t('about.backup_old', { days: b.old_after_days }))) : null,
      kv(t('about.legacy'), legacyText),
      old.old_data_folder ? h('p', { class: 'hint' }, t('about.legacy_folder')) : null,
      h('details', {}, h('summary', {}, t('about.more')),
        h('div', { class: 'stack' },
          kv(t('about.driver'), t('about.driver_value')),
          kv(t('about.wal'), size(d.wal_bytes)),
          kv(t('about.sync'), t(SYNC_MODES[l.synchronous] || SYNC_MODES[1])),
          kv(t('about.refs'), t(l.foreign_keys ? 'about.yes' : 'about.no')),
          kv(t('about.timeout'), t('about.timeout_value', { n: fmt(l.busy_timeout_ms / 1000, 0) })),
          kv(t('about.free'), size(d.free_bytes)),
          kv(t('about.pages'), t('about.pages_value', { count: d.page_count, size: size(d.page_size), free: d.free_pages })),
          kv(t('about.process'), l.workers ? t('about.process_of', { pid: l.worker_pid, workers: l.workers }) : t('about.process_value', { pid: l.worker_pid })),
          h('details', {}, h('summary', {}, t('about.migrations')),
            h('ul', { class: 'plain-list' }, d.migrations.applied.map((m) => h('li', {}, h('code', {}, m.filename), ' · ', when(m.applied_at))))),
          h('details', {}, h('summary', {}, `${t('about.tables')} (${d.tables})`),
            h('ul', { class: 'plain-list' }, Object.entries(d.rows).map(([name, n]) => h('li', {}, h('code', {}, name), ` · ${n}`)))))));
  }

  const draw = () => { if (part === 'over') { drawSummary(); drawApp(); } else { drawHealth(); drawLink(); } };
  async function load() {
    try { data = await api('GET', '/api/about'); draw(); } catch (e) { toast(e.message || t('about.unavailable'), 'error'); }
  }
  async function runDeep() {
    busy = true; deep = null; drawHealth();
    try { deep = await api('POST', '/api/about/check', {}); } catch { deep = { failed: true }; }
    busy = false; drawHealth();
  }
  async function copyDiagnosis() {
    const text = diagnosisText(data, deep);
    if (await copyText(text)) { manual = ''; toast(t('about.copied')); } else { manual = text; toast(t('about.copy_failed'), 'error'); }
    drawHealth();
  }
  load();
  if (part === 'over') {
    fill(summary, h('div', { class: 'about-sum-item' }, h('dt', { class: 'muted' }, t('about.sum_version')), h('dd', { class: 'muted' }, '…')));
    if (!releaseStatus()) initRelease().then(() => { if (data) drawSummary(); });          // the answer of the update check may come after the first draw
    return [summary, updateCard(), app];
  }
  return [health, link];
}

// The parts of the settings, in the order of the sub menu: [route, label key]. "Zakelijk" is only there when it is switched on.
// A regular user does not see the parts that are for administrators (the server refuses them whatever the screen shows).
const SECTIONS = [['algemeen', 'settings.tab_general'], ['weergave', 'settings.tab_appearance'], ['beveiliging', 'settings.tab_security'],
  ['ai-apps', 'settings.tab_aiapps'],
  ['zakelijk', 'settings.tab_business'], ['labels', 'settings.tab_labels'], ['filamenten', 'settings.tab_filaments'], ['notificaties', 'settings.tab_notifications'],
  ['gebruikers', 'settings.tab_users'], ['koppelingen', 'settings.tab_integrations'], ['ai', 'settings.tab_ai'], ['backup', 'settings.tab_backup'], ['systeem', 'settings.tab_system'], ['over', 'settings.tab_about']];
const ADMIN_SECTIONS = ['zakelijk', 'labels', 'gebruikers', 'koppelingen', 'ai', 'backup', 'systeem', 'over'];
// How the menu is grouped and which icon each part has. A part is only shown when `settingsMenu()` lets it through, a group without parts not at all.
const GROUPS = [['settings.group_personal', ['algemeen', 'weergave', 'beveiliging', 'notificaties', 'ai-apps']],
  ['settings.group_data', ['zakelijk', 'labels', 'filamenten']], ['settings.group_admin', ['gebruikers', 'koppelingen', 'ai', 'backup', 'systeem', 'over']]];
const SECTION_ICONS = { 'ai-apps': 'link-variant', algemeen: 'tune', weergave: 'theme-light-dark', beveiliging: 'shield-lock', notificaties: 'bell', zakelijk: 'domain',
  labels: 'label', filamenten: 'palette-swatch', gebruikers: 'account-group', koppelingen: 'link', ai: 'creation', backup: 'backup-restore', systeem: 'server', over: 'information-outline' };

/** The parts of the settings this person sees, grouped as the menu shows them: [[group label key, [[route, label key, icon], ...]], ...]. There is one
    list, for the menu on the left (where the parts stand under Settings) and for the menu of the page itself (a phone, or the menu folded away). */
export function settingsMenu({ prefs, user, aiImages }) {
  const admin = user.role === 'admin';
  const labels = new Map(SECTIONS.filter(([key]) => (admin || !ADMIN_SECTIONS.includes(key)) && (key !== 'zakelijk' || !!prefs.business_mode)
    && (key !== 'ai' || aiImages)));                                 // "AI-afbeeldingen" only when .env switches it on
  return GROUPS.map(([title, keys]) => [title, keys.filter((key) => labels.has(key)).map((key) => [key, labels.get(key), SECTION_ICONS[key]])])
    .filter(([, items]) => items.length);
}

/** The part of the settings an address opens: the one it names when this person has it, else the first. */
export const settingsSection = (ctx, requested) => (settingsMenu(ctx).some(([, items]) => items.some(([key]) => key === requested)) ? requested : 'algemeen');

export function settingsView(ctx, requested) {
  const { setPrefs, user, highlightPasskey } = ctx;
  const businessOn = () => !!ctx.prefs.business_mode;
  const admin = user.role === 'admin';
  const section = settingsSection(ctx, requested);
  // The address says what is shown: a part that is not there (Business while it is off) must not stay in the URL, or clicking its tab later would change nothing.
  if (requested && requested !== section) history.replaceState(null, '', `#/instellingen/${section}`);
  let vatTimer = null;
  const security = h('div', { class: 'stack' });
  const codesBox = h('div');

  const themeButtons = h('div', { class: 'segmented', role: 'group', 'aria-label': t('appearance.title') });
  const accentButtons = h('div', { class: 'swatches', role: 'group', 'aria-label': t('appearance.accent') });
  const custom = h('input', { type: 'color', 'aria-label': t('appearance.custom_accent'), value: ctx.prefs.accent || '#6c5ce7',
    onchange: (e) => setPrefs({ accent: e.target.value }) });

  // The bar at the bottom of a phone: floating (iOS-like, with a glass slider) or the native Android one. The slider shows at once while it moves.
  const navBox = h('div', { class: 'stack' });
  function drawNav() {
    const chosen = ['ios', 'android'].includes(ctx.prefs.navbar_style) ? ctx.prefs.navbar_style : 'auto';
    const style = navStyle(ctx.prefs);                            // what is shown: the choice, or the bar of this device
    const glass = Number.isInteger(ctx.prefs.navbar_glass) ? ctx.prefs.navbar_glass : 60;
    const choice = h('div', { class: 'segmented', role: 'group', 'aria-label': t('appearance.nav') },
      [['auto', 'appearance.nav_auto'], ['ios', 'appearance.nav_ios'], ['android', 'appearance.nav_android']].map(([value, label]) => h('button', { type: 'button', class: 'seg', 'aria-pressed': String(chosen === value),
        onclick: async () => { await setPrefs({ navbar_style: value }); drawNav(); } }, t(label))));
    const shown = h('output', { for: 'nav-glass' }, t('appearance.glass_value', { n: glass }));
    const slider = h('input', { type: 'range', id: 'nav-glass', min: 0, max: 100, step: 1, value: glass, 'aria-labelledby': 'nav-glass-label',
      oninput: (e) => { shown.textContent = t('appearance.glass_value', { n: e.target.value }); applyNavGlass(Number(e.target.value)); },
      onchange: (e) => setPrefs({ navbar_glass: Number(e.target.value) }) });
    fill(navBox,
      h('div', { class: 'toggle-row' }, h('div', {}, h('strong', {}, t('appearance.nav_style')), h('p', { class: 'muted' }, t('appearance.nav_hint')),
        h('p', { class: 'muted' }, chosen === 'auto' ? t('appearance.nav_auto_hint', { style: t(style === 'ios' ? 'appearance.nav_ios' : 'appearance.nav_android') }) : t(style === 'ios' ? 'appearance.nav_ios_hint' : 'appearance.nav_android_hint'))), choice),
      style === 'ios'
        ? h('div', { class: 'toggle-row' }, h('div', {}, h('strong', { id: 'nav-glass-label' }, t('appearance.glass')), h('p', { class: 'muted' }, t('appearance.glass_hint'))),
          h('div', { class: 'nav-glass' }, slider, shown))
        : null);
  }

  function drawAppearance() {
    themeButtons.replaceChildren(...THEMES.map(([value, label]) => h('button', {
      type: 'button', class: 'seg', 'aria-pressed': String((ctx.prefs.theme || 'system') === value),
      onclick: async () => { await setPrefs({ theme: value }); drawAppearance(); },
    }, t(label))));
    accentButtons.replaceChildren(...ACCENTS.map(([value, label]) => {
      const active = (ctx.prefs.accent || '#6c5ce7').toLowerCase() === value;
      const b = h('button', { type: 'button', class: 'swatch', 'aria-label': t(label), 'aria-pressed': String(active),
        onclick: async () => { await setPrefs({ accent: value }); drawAppearance(); } }, active ? '✓' : '');
      b.style.setProperty('--swatch', value);
      return b;
    }), custom);
  }

  async function addPasskey() {
    try {
      const options = await api('POST', '/api/auth/credentials/options');
      const credential = await createPasskey(options);
      const label = window.prompt(t('passkey.name_prompt'), t('passkey.default_name')) || t('passkey.default_name');
      await api('POST', '/api/auth/credentials/verify', { credential, label });
      toast(t('passkey.added'));
      loadSecurity();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function removePasskey(c) {
    if (!(await confirmDialog(t('passkey.remove_confirm', { label: c.label })))) return;
    try {
      const credential = await confirmWithPasskey('delete-credential', c.id);
      await api('DELETE', `/api/auth/credentials/${c.id}`, { credential });
      toast(t('passkey.removed'));
      loadSecurity();
    } catch (e) { toast(e.message, 'error'); }
  }

  async function regenerate() {
    if (!(await confirmDialog(t('recovery.regen_confirm'), t('recovery.new_codes')))) return;
    try {
      const proof = await confirmIdentity({ action: 'regenerate-recovery', title: t('recovery.confirm_title'), message: t('recovery.confirm_msg'), confirmLabel: t('recovery.new_codes') });
      if (!proof) return;
      const { recovery_codes: codes } = await api('POST', '/api/auth/recovery/regenerate', proof);
      codesBox.replaceChildren(
        h('p', {}, h('strong', {}, t('recovery.save_now')), ' ', t('recovery.not_shown_again')),
        h('ul', { class: 'codes' }, codes.map((c) => h('li', {}, c))));
      loadSecurity(true);
    } catch (e) { toast(e.message, 'error'); }
  }

  async function loadSecurity(keepCodes = false) {
    try {
      const { credentials, recovery_codes_remaining: remaining } = await api('GET', '/api/auth/credentials');
      const { enabled: hasPassword } = await api('GET', '/api/auth/password/status');       // with a password the last passkey may go: there is another way in
      if (!keepCodes) codesBox.replaceChildren();
      fill(security,
        h('ul', { class: 'plain-list' }, credentials.map((c) => h('li', { class: 'list-row' },
          h('div', {}, h('strong', {}, c.label),
            h('p', { class: 'muted' }, t('passkey.added_on', { date: formatDate(c.created_at) }) +
              (c.last_used_at ? ` · ${t('passkey.last_used', { date: formatDate(c.last_used_at) })}` : ''))),
          credentials.length > 1 || hasPassword
            ? h('button', { class: 'btn small danger', type: 'button', 'aria-label': t('common.delete_named', { name: c.label }), onclick: () => removePasskey(c) }, icon('trash'))
            : null))),
        h('div', { class: 'row' }, h('button', { class: `btn${highlightPasskey ? ' primary' : ''}`, type: 'button', onclick: addPasskey }, icon('key'), h('span', {}, t('passkey.add')))),
        h('div', { class: 'list-row' },
          h('div', {}, h('strong', {}, t('auth.recovery_codes')),
            h('p', { class: 'muted' }, t('recovery.remaining', { n: remaining }))),
          h('button', { class: 'btn small', type: 'button', onclick: regenerate }, t('recovery.new_codes'))),
        codesBox);
    } catch (e) { toast(e.message, 'error'); }
  }

  // The parts of the settings stand under Settings in the menu on the left. Where that menu is not there (a phone) or is folded away, the page shows them itself:
  // a row you can swipe on a phone, a column beside the page next to the folded menu (the css decides, the markup is the same).
  const subnav = h('nav', { class: 'settings-nav', 'aria-label': t('settings.sections') });
  const drawSubnav = () => {
    subnav.replaceChildren(...settingsMenu(ctx).map(([title, items]) => h('div', { class: 'settings-group', role: 'group', 'aria-label': t(title) },
      h('p', { class: 'settings-group-title', 'aria-hidden': 'true' }, t(title)),
      ...items.map(([key, label, name]) => h('a', { href: `#/instellingen/${key}`, 'aria-current': key === section ? 'page' : null },
        icon(name), h('span', {}, t(label)))))));
    ctx.redrawMenu?.();                                              // the same parts stand under Settings in the menu on the left
  };
  drawSubnav();
  requestAnimationFrame(() => subnav.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' }));   // on a phone the open part may be off screen

  // Only the part that is open is built: the others would fetch things nobody looks at.
  const parts = {
    algemeen: () => [
      h('div', { class: 'glass card stack' }, h('h2', {}, t('settings.tab_general')),
        switchRow(t('appearance.blur'), t('appearance.blur_hint'), !!ctx.prefs.blur_costs, (on) => setPrefs({ blur_costs: on })),
        admin ? field(t('business.currency'), h('select', { onchange: (e) => setPrefs({ currency: e.target.value }) },
          CURRENCIES.map((c) => h('option', { value: c, selected: (ctx.prefs.currency || 'EUR') === c }, currencyName(c)))), t('business.currency_hint')) : null,
        admin ? field(t('business.rounding'), h('select', { onchange: (e) => setPrefs({ price_rounding: e.target.value }) },
          ROUNDINGS.map(([v, l]) => h('option', { value: v, selected: (ctx.prefs.price_rounding || 'none') === v }, t(l))))) : null,
        admin ? switchRow(t('general.business'), t('general.business_hint'), businessOn(), async (on) => { await setPrefs({ business_mode: on }); drawSubnav(); }) : null),
      installCard()],
    weergave: () => {
      drawAppearance();
      drawNav();
      return [h('div', { class: 'glass card stack' }, h('h2', {}, t('appearance.title')),
        h('div', { class: 'toggle-row' }, h('div', {}, h('strong', {}, t('appearance.language')), h('p', { class: 'muted' }, t('appearance.language_hint'))), langSwitch(ctx.setLanguage, { all: true })),
        h('div', { class: 'toggle-row' }, h('div', {}, h('strong', {}, t('appearance.theme')), h('p', { class: 'muted' }, t('appearance.theme_hint'))), themeButtons),
        h('div', { class: 'toggle-row' }, h('div', {}, h('strong', {}, t('appearance.accent')), h('p', { class: 'muted' }, t('appearance.accent_hint'))), accentButtons)),
      h('div', { class: 'glass card stack' }, h('h2', {}, t('appearance.nav')), navBox)];
    },
    beveiliging: () => {
      loadSecurity();
      return [h('div', { class: 'glass card stack' }, h('h2', {}, t('security.title')), h('p', { class: 'muted' }, t('security.hint')), security), passwordCard()];
    },
    zakelijk: () => [
      h('div', { class: 'glass card stack' }, h('h2', {}, t('business.title')),
        h('p', { class: 'muted' }, t('business.hint')),
        h('div', { class: 'two' },
          field(t('business.vat'), numberInput(ctx.prefs.vat_pct ?? '21', (v) => {
            clearTimeout(vatTimer);
            vatTimer = setTimeout(() => setPrefs({ vat_pct: v.replace(',', '.') }), 600);
          }, { list: 'vat-presets-settings' }), t('business.vat_hint'))),
        h('datalist', { id: 'vat-presets-settings' }, ['0', '9', '21'].map((v) => h('option', { value: v })))),
      companyCard(ctx), qrCard(ctx), invoiceLogoCard(), invoiceTemplateCard()],
    labels: () => [labelTemplatesCard(ctx)],
    filamenten: () => filamentLibraryCards({ admin }),
    notificaties: () => notificationsCards(ctx),
    'ai-apps': () => aiAppsCards({ admin }),
    gebruikers: () => usersCards(),
    koppelingen: () => integrationsCards([sourceCards()]),
    ai: () => [aiSettingsCard(), aiUsageCard(), aiLogCard()],
    backup: () => [backupCard()],
    systeem: () => [...aboutCards('systeem'), resetCard()],
    over: () => aboutCards('over'),
  };
  return h('section', { class: 'page' },
    h('header', { class: 'page-head' }, h('div', {}, h('h1', {}, t('nav.settings')))),
    h('p', { class: 'muted page-intro' }, t('settings.signed_in_as', { name: user.display_name }), ' ',
      h('span', { class: `badge${admin ? '' : ' muted'}` }, user.is_owner ? t('users.owner') : admin ? t('users.admin') : t('users.user'))),
    h('div', { class: 'settings-layout' }, subnav,
      h('div', { class: 'settings-content stack' },
        highlightPasskey && section === 'beveiliging' ? h('p', { class: 'notice', role: 'status' }, t('settings.recovered')) : null,
        ...parts[section]())));
}
