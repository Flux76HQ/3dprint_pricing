// Settings -> AI apps: connect Claude, ChatGPT or Copilot to this app (the MCP server, backend/app/mcp_http.py). Everybody connects their own assistant and
// sees and withdraws their own connections; an administrator also switches the server on or off, sets its public address and makes client ids by hand for an
// assistant that cannot register itself.
import { api } from './api.js';
import { formatDateTime, t } from './i18n.js';
import { confirmDialog, field, fill, h, icon, switchRow, toast } from './ui.js';

const KINDS = { read: ['ok', 'aiapps.reads'], create: ['warn', 'aiapps.creates'], change: ['warn', 'aiapps.changes'] };

const copyRow = (value, label) => {
  const input = h('input', { type: 'text', class: 'mono', readonly: true, value, 'aria-label': label, onfocus: (e) => e.target.select() });
  return h('div', { class: 'row nowrap' }, input, h('button', { class: 'btn', type: 'button', onclick: async () => {
    try { await navigator.clipboard.writeText(value); toast(t('common.copied')); } catch { input.select(); toast(t('common.copy_failed'), 'error'); }
  } }, icon('copy'), h('span', {}, t('common.copy'))));
};

const guide = (title, steps, ...extra) => h('details', {}, h('summary', {}, title), h('div', { class: 'stack' }, h('ol', {}, steps.map((s) => h('li', {}, s))), ...extra));

const code = (text) => h('pre', { class: 'mono breakable' }, text);

/** The steps per assistant. The names between quotes are those of the assistant's own screens. */
function guides(url) {
  const origin = url.replace(/\/mcp$/, '');
  return [
    guide('Claude', [t('aiapps.claude_1'), t('aiapps.claude_2'), t('aiapps.sign_in')]),
    guide('Claude Code', [t('aiapps.claudecode_1'), t('aiapps.claudecode_2')], code(`claude mcp add --transport http 3dprint ${url}`)),
    guide('ChatGPT', [t('aiapps.chatgpt_1'), t('aiapps.chatgpt_2'), t('aiapps.sign_in')]),
    guide('Microsoft Copilot Studio', [t('aiapps.studio_1'), t('aiapps.studio_2'), t('aiapps.studio_3')],
      h('p', { class: 'muted' }, t('aiapps.studio_manual')),
      code(`Authorization URL: ${origin}/oauth/authorize\nToken URL: ${origin}/oauth/token\nRefresh URL: ${origin}/oauth/token\nScopes: printpricing`)),
    guide('GitHub Copilot (VS Code)', [t('aiapps.vscode_1'), t('aiapps.vscode_2'), t('aiapps.sign_in')],
      code(JSON.stringify({ servers: { '3dprint': { type: 'http', url } } }, null, 2))),
    guide('GitHub Copilot CLI', [t('aiapps.cli_1'), t('aiapps.sign_in')]),
    h('p', { class: 'hint' }, t('aiapps.cloud_agent')),
  ];
}

export function aiAppsCards({ admin }) {
  const connect = h('div', { class: 'stack' }, h('p', { class: 'muted' }, t('common.loading')));
  const can = h('div', { class: 'stack' });
  const apps = h('div', { class: 'stack' });
  const server = h('div', { class: 'stack' });
  const manual = h('div', { class: 'stack' });

  async function revoke(app) {
    if (!(await confirmDialog(t('aiapps.revoke_msg', { name: app.name }), t('aiapps.revoke')))) return;
    try { await api('DELETE', `/api/mcp/apps/${app.client_id}`); toast(t('aiapps.revoked')); load(); } catch (e) { toast(e.message, 'error'); }
  }

  async function save(change) {
    try { await api('PUT', '/api/mcp/settings', change); toast(t('common.saved')); } catch (e) { toast(e.message, 'error'); }
    load();
  }

  function drawServer(data) {
    const address = h('input', { type: 'url', inputmode: 'url', autocomplete: 'off', value: data.public_url || '', placeholder: location.origin });
    fill(server,
      switchRow(t('aiapps.enabled'), t('aiapps.enabled_hint'), data.enabled, (on) => save({ enabled: on })),
      field(t('aiapps.public_url'), address, t('aiapps.public_url_hint')),
      h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: () => save({ public_url: address.value.trim() }) }, t('common.save'))));
  }

  async function loadClients() {
    let clients;
    try { clients = await api('GET', '/api/mcp/clients'); } catch (e) { fill(manual, h('p', { class: 'error', role: 'alert' }, e.message)); return; }
    const name = h('input', { type: 'text', autocomplete: 'off', maxlength: 100, required: true, placeholder: 'Copilot Studio' });
    const made = h('div', { class: 'stack' });
    const row = (client) => {
      const redirect = h('input', { type: 'url', inputmode: 'url', autocomplete: 'off', value: client.redirect_uri || '' });
      return h('li', { class: 'stack' },
        h('div', { class: 'list-row' }, h('div', {}, h('strong', {}, client.name), h('p', { class: 'muted breakable' }, client.client_id)),
          h('button', { class: 'btn small danger', type: 'button', 'aria-label': t('common.delete_named', { name: client.name }), onclick: async () => {
            if (!(await confirmDialog(t('aiapps.client_delete', { name: client.name })))) return;
            try { await api('DELETE', `/api/mcp/clients/${client.client_id}`); loadClients(); load(); } catch (e) { toast(e.message, 'error'); }
          } }, icon('trash'))),
        field(t('aiapps.callback'), redirect, t('aiapps.callback_hint')),
        h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button', onclick: async () => {
          try { await api('PUT', `/api/mcp/clients/${client.client_id}`, { redirect_uri: redirect.value.trim() }); toast(t('common.saved')); } catch (e) { toast(e.message, 'error'); }
        } }, t('common.save'))));
    };
    fill(manual,
      clients.length ? h('ul', { class: 'plain-list stack' }, clients.map(row)) : null,
      h('form', { class: 'stack', onsubmit: async (event) => {
        event.preventDefault();
        try {
          const client = await api('POST', '/api/mcp/clients', { name: name.value.trim() });
          await loadClients();
          // Shown after the list is drawn again, in the new one's place: the secret is not kept by the server and is not shown twice.
          fill(manual.querySelector('.once'), h('div', { class: 'notice info stack', role: 'status' },
            h('strong', {}, t('aiapps.client_once')), h('span', {}, 'Client ID'), copyRow(client.client_id, 'Client ID'),
            h('span', {}, 'Client secret'), copyRow(client.client_secret, 'Client secret')));
        } catch (e) { toast(e.message, 'error'); }
      } }, field(t('aiapps.client_name'), name), h('div', { class: 'row' }, h('button', { class: 'btn', type: 'submit' }, icon('plus'), h('span', {}, t('aiapps.client_add'))))),
      Object.assign(made, { className: 'stack once' }));
  }

  async function load() {
    let data;
    try { data = await api('GET', '/api/mcp'); } catch (e) { fill(connect, h('p', { class: 'error', role: 'alert' }, e.message)); return; }
    fill(connect,
      data.enabled ? null : h('p', { class: 'notice' }, t('aiapps.off')),
      data.enabled ? [h('p', { class: 'muted' }, t('aiapps.address_hint')), copyRow(data.url, t('aiapps.address')),
        data.secure ? null : h('p', { class: 'notice' }, t('aiapps.insecure')), ...guides(data.url)] : null);
    fill(can, h('p', { class: 'muted' }, t('aiapps.never')), h('ul', { class: 'plain-list' }, data.tools.map((tool) => {
      const [cls, key] = KINDS[tool.kind];
      return h('li', { class: 'list-row' }, h('span', {}, tool.title), h('span', { class: `pill ${cls}` }, t(key)));
    })));
    fill(apps, data.apps.length ? h('ul', { class: 'plain-list' }, data.apps.map((app) => h('li', { class: 'list-row' },
      h('div', {}, h('strong', {}, app.name), h('p', { class: 'muted' }, app.last_used_at
        ? t('aiapps.used', { date: formatDateTime(app.last_used_at) }) : t('aiapps.never_used'))),
      h('button', { class: 'btn small danger', type: 'button', onclick: () => revoke(app) }, t('aiapps.revoke')))))
      : h('p', { class: 'muted' }, t('aiapps.none')));
    if (data.can_configure) drawServer(data);
  }

  load();
  if (admin) loadClients();
  const card = (title, ...body) => h('div', { class: 'glass card stack' }, h('h2', {}, title), ...body);
  return [
    h('p', { class: 'muted page-intro' }, t('aiapps.intro')),
    admin ? card(t('aiapps.server'), server) : null,
    card(t('aiapps.connect'), connect),
    card(t('aiapps.apps'), apps),
    card(t('aiapps.can'), can),
    admin ? card(t('aiapps.clients'), h('p', { class: 'muted' }, t('aiapps.clients_hint')), manual) : null,
  ].filter(Boolean);
}
