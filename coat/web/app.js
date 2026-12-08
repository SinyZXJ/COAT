import { sourceOffset } from './selection.js';
import { esc, labels, mountEditor, mountReview, renderPlan, sendTranslation } from './editors.js';
import {
  readDraft,
  saveDraft,
  saveRecording,
  recordingParts,
  clearRecording,
  uuid,
  upload,
  inlineAsset,
} from './storage.js';
import { pcmWav } from './audio-workspace.js';

const app = document.querySelector('#app'),
  connection = document.querySelector('#connection');
const ownerBase = '/api/v2/owner';
const fragment = new URLSearchParams(location.hash.slice(1));
if (fragment.has('owner')) {
  sessionStorage.setItem('coat-owner', fragment.get('owner'));
  history.replaceState(null, '', location.pathname + location.search);
}
const ownerToken = sessionStorage.getItem('coat-owner');
const initialSource = fragment.get('source');
const guestToken = location.pathname.match(/^\/c\/([A-Za-z0-9_-]+)$/)?.[1];
let tasks = [],
  current = null,
  connectionState = {},
  disposers = [],
  view = 'tasks',
  selected = new Map(),
  savedPlan = null,
  refreshTimer;
const $ = (s, r = app) => r.querySelector(s);
const workflows = [
  { action: 'Record a take', format: 'Adobe Audition · .sesx', extensions: ['sesx'] },
  { action: 'Review fields', format: 'Scene graph or other JSON', extensions: ['json'] },
  {
    action: 'Revise text or code',
    format: 'UTF-8 text',
    extensions: [
      'txt',
      'md',
      'markdown',
      'rst',
      'tex',
      'py',
      'js',
      'ts',
      'tsx',
      'jsx',
      'rs',
      'c',
      'h',
      'cpp',
      'go',
      'java',
      'rb',
      'sh',
      'yaml',
      'yml',
      'toml',
      'html',
      'css',
    ],
  },
  { action: 'Review table cells', format: 'Excel XLSX · CSV', extensions: ['xlsx', 'csv'] },
  { action: 'Translate subtitles', format: 'SRT or WebVTT', extensions: ['srt', 'vtt'] },
  { action: 'Revise a presentation or PDF', format: 'PowerPoint · PDF', extensions: ['pptx', 'pdf'] },
  { action: 'Edit document text', format: 'Word · InDesign IDML', extensions: ['docx', 'idml'] },
  { action: 'Annotate or replace an image', format: 'PNG or JPEG', extensions: ['png', 'jpg', 'jpeg'] },
];
function cleanup() {
  for (const dispose of disposers.splice(0)) dispose?.();
}
function error(message, root = app) {
  let e = root.querySelector('[data-error]');
  if (!e) {
    e = document.createElement('p');
    e.dataset.error = '';
    e.className = 'error';
    e.setAttribute('role', 'alert');
    root.prepend(e);
  }
  e.textContent = message || '';
  e.hidden = !message;
}
async function request(path, options = {}) {
  const headers = { ...(options.owner ? { Authorization: 'Bearer ' + ownerToken } : {}), ...options.headers };
  let body = options.body;
  if (body !== undefined && !(body instanceof Blob)) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(body);
  }
  const response = await fetch(path, {
    method: options.method || 'GET',
    headers,
    body,
    signal: options.signal || AbortSignal.timeout(60000),
  });
  if (!response.ok) {
    let detail;
    try {
      detail = await response.json();
    } catch {
      detail = { error: response.statusText };
    }
    const failure = new Error(detail.error || 'The request failed.');
    failure.status = response.status;
    failure.code = detail.code;
    throw failure;
  }
  return response;
}
const api = async (path, options = {}) => (await request(path, options)).json();
const host = (suffix, options = {}) => api(ownerBase + '/' + suffix, { ...options, owner: true });
function download(blob, name) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}
function helper(root, changed = () => {}) {
  return {
    esc,
    api: (path) => request(path, { owner: !guestToken }),
    error: (m) => error(m, root),
    changed,
    newDraft: () => {},
    recordChunk: () => {},
  };
}
function run(button, action) {
  button.onclick = async () => {
    button.disabled = true;
    try {
      await action();
    } catch (e) {
      error(e.message);
    } finally {
      if (button.isConnected) button.disabled = false;
    }
  };
}

async function updateConnection() {
  if (guestToken) return;
  connectionState = await host('connection');
  connection.textContent =
    connectionState.status === 'ready'
      ? connectionState.mode === 'lan'
        ? 'Local network'
        : 'Sharing on'
      : 'Share';
  connection.classList.toggle('connected', connectionState.status === 'ready');
}
async function connectDialog() {
  const dialog = document.createElement('dialog');
  dialog.innerHTML = `<form method="dialog" class="dialog-head"><h2>Share your workspace</h2><button aria-label="Close">×</button></form><label class="field"><span>Connection</span><select id="mode"><option value="remote">Remote · Tailscale Funnel</option><option value="lan">Local network</option><option value="custom">Existing HTTPS address</option></select></label><p class="hint" id="connection-hint"></p><label class="field" id="custom" hidden><span>HTTPS address</span><input type="url" placeholder="https://…"></label><div data-state role="status"></div><div class="actions"><button class="primary" id="connect">Connect</button><button id="disconnect">Stop sharing</button></div>`;
  document.body.append(dialog);
  dialog.showModal();
  const state = dialog.querySelector('[data-state]'),
    mode = dialog.querySelector('#mode');
  mode.value = connectionState.mode || 'remote';
  mode.onchange = () => {
    dialog.querySelector('#custom').hidden = mode.value !== 'custom';
    dialog.querySelector('#connection-hint').textContent = {
      remote:
        'For people on other networks. Sign in to Tailscale on this computer and enable Funnel. Guests only need a browser.',
      lan: 'For people on the same network. Recording on another device requires a trusted HTTPS address.',
      custom: 'Use an HTTPS address that already forwards to the guest port.',
    }[mode.value];
  };
  mode.onchange();
  function show() {
    dialog.querySelector('#disconnect').hidden = connectionState.status === 'stopped';
    state.textContent = connectionState.message || '';
    const match = connectionState.message?.match(/https:\/\/login\.tailscale\.com\/[^\s]+/);
    if (match) {
      const a = document.createElement('a');
      a.href = match[0];
      a.textContent = 'Open Tailscale setup';
      a.target = '_blank';
      a.rel = 'noreferrer';
      state.append(document.createElement('br'), a);
    }
  }
  show();
  dialog.querySelector('#connect').onclick = async () => {
    try {
      connectionState = await host('connection', {
        method: 'POST',
        body: {
          mode: mode.value,
          url: mode.value === 'custom' ? dialog.querySelector('#custom input').value : undefined,
        },
      });
      show();
      await updateConnection();
      if (connectionState.status === 'ready') {
        dialog.close();
        await loadOwner();
      }
    } catch (e) {
      state.textContent = e.message;
    }
  };
  dialog.querySelector('#disconnect').onclick = async () => {
    connectionState = await host('connection', { method: 'POST', body: { action: 'stop' } });
    show();
    await updateConnection();
  };
  const timer = setInterval(async () => {
    try {
      const old = connectionState.status;
      await updateConnection();
      show();
      if (old !== 'ready' && connectionState.status === 'ready') {
        dialog.close();
        await loadOwner();
      }
    } catch (e) {
      state.textContent = e.message;
    }
  }, 2000);
  dialog.onclose = () => {
    clearInterval(timer);
    dialog.remove();
  };
}

async function chooseFile(choose, { action = 'Open a file', format, extensions } = {}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'file-dialog';
  dialog.innerHTML = `<form method="dialog" class="dialog-head"><h2>${esc(action)}</h2><button aria-label="Close">×</button></form><div data-files></div>`;
  document.body.append(dialog);
  dialog.showModal();
  const root = dialog.querySelector('[data-files]');
  async function browse(path) {
    try {
      const data = await host('sources' + (path ? '?path=' + encodeURIComponent(path) : ''));
      if (!dialog.open) return;
      const entries = extensions
        ? data.entries.filter(
            (entry) =>
              entry.directory || extensions.some((ext) => entry.name.toLowerCase().endsWith('.' + ext)),
          )
        : data.entries;
      root.innerHTML = `<div class="file-path">${data.parent ? '<button data-up aria-label="Parent folder">↑</button>' : ''}<span>${esc(data.path)}</span></div><div class="files">${entries.map((e, i) => `<button data-file="${i}"><span aria-hidden="true">${e.directory ? '▸' : '·'}</span>${esc(e.name)}</button>`).join('')}</div>${entries.some((e) => !e.directory) ? '' : `<p class="muted">${format ? `No matching files in this folder. Choose ${esc(format)}.` : 'No files in this folder.'}</p>`}`;
      root.querySelector('[data-up]')?.addEventListener('click', () => browse(data.parent));
      root.querySelectorAll('[data-file]').forEach(
        (button) =>
          (button.onclick = async () => {
            const entry = entries[Number(button.dataset.file)];
            if (entry.directory) return browse(entry.path);
            dialog.close();
            try {
              await choose(entry.path);
            } catch (e) {
              error(e.message);
            }
          }),
      );
    } catch (e) {
      error(e.message, root);
    }
  }
  dialog.onclose = () => dialog.remove();
  await browse();
}

async function createSource(path, extension) {
  const source = await host('sources/inspect', { method: 'POST', body: { path, extension } });
  cleanup();
  view = 'create';
  savedPlan = null;
  selected.clear();
  let scope = {},
    guidePath = '';
  app.innerHTML = `<section class="page-head"><div><button class="back" id="back">← Workspace</button><h1>${esc(source.name)}</h1></div></section><section class="panel source-form"><div id="source-select"></div><label class="field"><span>Invitation title</span><input id="title" value="${esc(source.name)}"></label><label class="field"><span>What would you like help with?</span><textarea id="instructions" rows="2"></textarea></label><div class="actions"><button class="primary" id="create">Create invitation</button><span id="scope-status" role="status"></span></div></section>`;
  $('#back').onclick = loadOwner;
  const root = $('#source-select'),
    status = $('#scope-status');
  if (source.extension) {
    root.innerHTML = '<p>Shared with the guest</p><div class="prose-text"></div>';
    root.querySelector('.prose-text').textContent = source.description;
  } else if (source.kind === 'text.replace') {
    root.innerHTML = `<label class="field"><span>Select the passage to share</span><textarea class="source-text" rows="16" readonly aria-label="Select the passage to share"></textarea></label><button class="subtle" data-all>Select all</button>`;
    const input = $('textarea', root);
    input.value = source.text;
    const select = () => {
      scope = {
        start: sourceOffset(source.text, input.selectionStart),
        end: sourceOffset(source.text, input.selectionEnd),
      };
      status.textContent = scope.end - scope.start + ' characters selected';
    };
    input.onselect = select;
    input.onkeyup = select;
    input.onmouseup = select;
    $('[data-all]', root).onclick = () => {
      input.focus();
      input.select();
      select();
    };
  } else if (['json.fields', 'xlsx.cells', 'docx.text', 'idml.text'].includes(source.kind)) {
    const documentText = ['docx.text', 'idml.text'].includes(source.kind);
    root.innerHTML = `${documentText ? '<p>Select the text to share</p>' : ''}<div class="selection-list">${source.fields.map((f, i) => `<label><input type="checkbox" value="${i}"><span>${esc(documentText ? f.label : f.path)}</span><span class="muted">${esc(documentText ? f.value : JSON.stringify(f.value))}</span></label>`).join('')}</div>`;
    root.onchange = () => {
      scope = {
        pointers: [...root.querySelectorAll('input:checked')].map((i) => source.fields[Number(i.value)].path),
      };
      status.textContent = scope.pointers.length + ' fields selected';
    };
  } else if (source.kind === 'csv.cells') {
    root.innerHTML = `<div class="table-scroll"><table><thead><tr><th></th>${source.rows[0].map((v) => `<th>${esc(v)}</th>`).join('')}</tr></thead><tbody>${source.rows
      .slice(1)
      .map(
        (row, r) =>
          `<tr><th>${r + 1}</th>${row.map((v, c) => `<td><label><input type="checkbox" data-row="${r}" data-col="${c}"><span>${esc(v)}</span></label></td>`).join('')}</tr>`,
      )
      .join(
        '',
      )}</tbody></table></div><label class="check-field"><input type="checkbox" data-numeric><span>Treat selected cells as numbers</span></label>`;
    root.onchange = () => {
      scope = {
        cells: [...root.querySelectorAll('[data-row]:checked')].map((e) => [
          Number(e.dataset.row),
          Number(e.dataset.col),
        ]),
      };
      status.textContent = scope.cells.length + ' cells selected';
    };
  } else if (source.kind === 'subtitle.cues') {
    root.innerHTML = `<div class="selection-list">${source.cues.map((c) => `<label><input type="checkbox" value="${esc(c.id)}"><span class="muted">${esc(c.start)} → ${esc(c.end)}</span><span>${esc(c.text)}</span></label>`).join('')}</div>`;
    root.onchange = () => {
      scope = { cue_ids: [...root.querySelectorAll('input:checked')].map((i) => i.value) };
      status.textContent = scope.cue_ids.length + ' cues selected';
    };
  } else if (source.kind === 'image.annotate') {
    root.innerHTML = `<label class="field"><span>Invite someone to</span><select id="image-workflow"><option value="image.annotate" ${source.can_annotate ? '' : 'disabled'}>Annotate this image</option><option value="image.replace" ${source.can_annotate ? '' : 'selected'}>Replace this image</option></select></label><p>The invitation shares the entire image.</p><img class="source-image" alt="Selected image">`;
    const blob = await (
      await request(ownerBase + '/sources/image?path=' + encodeURIComponent(path), { owner: true })
    ).blob();
    const url = URL.createObjectURL(blob);
    $('img', root).src = url;
    disposers.push(() => URL.revokeObjectURL(url));
    status.textContent = `${source.width} × ${source.height}`;
  } else if (['pptx.replace', 'pdf.replace'].includes(source.kind)) {
    root.innerHTML = `<p>${esc(source.description)} · The invitation shares the entire file for revision.</p>`;
  } else if (source.kind === 'audio.record') {
    root.innerHTML = `<div class="audio-source"><label class="field"><span>Reference WAV</span><div class="inline"><input id="guide-path" readonly><button data-guide>Choose…</button></div></label><div class="form-row"><label class="field"><span>Start · seconds</span><input id="start" type="number" min="0" value="0" step="0.001"></label><label class="field"><span>BPM</span><input id="bpm" type="number" value="120" min="20" max="300"></label><label class="field"><span>Bars</span><input id="bars" type="number" value="4" min="1"></label><label class="field"><span>Beats / bar</span><input id="beats" type="number" value="4" min="1" max="12"></label></div><p class="muted">The reference WAV must match the selected musical length and the session’s ${source.session.sample_rate} Hz sample rate.</p></div>`;
    $('[data-guide]', root).onclick = () =>
      chooseFile(
        (p) => {
          guidePath = p;
          $('#guide-path').value = p.split(/[\\/]/).pop();
        },
        { action: 'Choose a reference WAV', format: 'a PCM WAV file', extensions: ['wav'] },
      );
  }
  run($('#create'), async () => {
    let config = {};
    if (source.kind === 'audio.record') {
      if (!guidePath) throw new Error('Choose the reference WAV for this recording.');
      scope = { start_seconds: Number($('#start').value) };
      config = {
        bpm: Number($('#bpm').value),
        bars: Number($('#bars').value),
        beats_per_bar: Number($('#beats').value),
        count_in_bars: 1,
      };
    }
    if (source.kind === 'csv.cells' && $('[data-numeric]', root).checked)
      config = { numeric: (scope.cells || []).map((c) => c.join(':')) };
    if (source.kind === 'text.replace' && !(scope.end > scope.start))
      throw new Error('Select a passage to share.');
    const task = await host('sources/tasks', {
      method: 'POST',
      body: {
        path,
        extension,
        scope,
        config,
        title: $('#title').value,
        instructions: $('#instructions').value,
        guide_path: guidePath || undefined,
        workflow: $('#image-workflow')?.value,
      },
    });
    current = task.id;
    await loadOwner();
  });
}

async function loadOwner() {
  cleanup();
  view = 'tasks';
  selected.clear();
  savedPlan = null;
  tasks = (await host('tasks')).tasks;
  await updateConnection();
  if (!tasks.some((t) => t.id === current)) current = tasks[0]?.id;
  renderOwner();
}
function renderStart() {
  cleanup();
  view = tasks.length ? 'start' : 'tasks';
  app.innerHTML = `<section class="page-head"><div>${tasks.length ? '<button class="back" id="back-to-invitations">← Invitations</button>' : ''}<h1>New invitation</h1></div><button class="primary" id="open-file">Open file</button></section><div class="workflows" role="group" aria-label="Choose a workflow">${workflows.map(({ action, format }, i) => `<button class="workflow" data-workflow="${i}"><strong>${esc(action)}</strong><span>${esc(format)}</span></button>`).join('')}</div>`;
  $('#open-file').onclick = () => chooseFile(openSource);
  $('#back-to-invitations')?.addEventListener('click', loadOwner);
  app.querySelectorAll('[data-workflow]').forEach((button) => {
    const workflow = workflows[Number(button.dataset.workflow)];
    button.onclick = () => chooseFile((path) => createSource(path, workflow.extension), workflow);
  });
}

function renderOwner() {
  if (!tasks.length) return renderStart();
  cleanup();
  view = 'tasks';
  if (!tasks.some((t) => t.id === current)) current = tasks[0].id;
  app.innerHTML = `<section class="page-head"><h1>Your work</h1><button class="primary" id="new-invitation">New invitation</button></section><div class="workspace"><nav class="task-list" aria-label="Invitations">${tasks.map((t) => `<button data-task="${t.id}" class="${t.id === current ? 'selected' : ''}"><strong>${esc(t.title)}</strong><span>${esc(labels[t.kind] || t.kind)}${t.submissions.some((s) => s.status === 'pending') ? ' · ' + t.submissions.filter((s) => s.status === 'pending').length + ' to review' : ''}</span></button>`).join('')}</nav><section class="panel" id="detail"></section></div>`;
  $('#new-invitation').onclick = renderStart;
  app.querySelectorAll('[data-task]').forEach(
    (e) =>
      (e.onclick = () => {
        current = e.dataset.task;
        selected.clear();
        savedPlan = null;
        renderOwner();
      }),
  );
  renderTask();
}
function renderTask() {
  const task = tasks.find((t) => t.id === current),
    root = $('#detail');
  const related = tasks.filter(
    (t) =>
      t.kind === task.kind &&
      (task.source?.path
        ? t.source?.path === task.source.path && t.source?.version === task.source.version
        : t.id === task.id),
  );
  const contributions = related.flatMap((t) => t.submissions.map((s) => ({ task: t, sub: s })));
  root.innerHTML = `<div class="detail-head"><h2>${esc(task.title)}</h2><button id="refresh" aria-label="Refresh contributions">↻</button></div>${task.instructions ? `<p class="instructions">${esc(task.instructions)}</p>` : ''}<div class="invitations">${task.invitations.map((i) => `<div class="invite-row"><span>${esc(i.label || 'Invitation')}</span><button data-copy="${i.id}" ${i.status !== 'open' || task.status !== 'open' ? 'disabled' : ''}>${connectionState.status === 'ready' ? 'Copy invitation link' : 'Connect to share'}</button>${i.status === 'open' ? `<button class="subtle" data-revoke="${i.id}" aria-label="Close ${esc(i.label || 'invitation')}">Close</button>` : '<span class="muted">Closed</span>'}</div>`).join('')}<div class="inline"><input id="invite-name" aria-label="Collaborator name" placeholder="Collaborator name"><button id="invite">Add invitation</button></div></div><div id="contributions">${contributions.length ? '' : '<p class="empty">Send the invitation link to your collaborator. Keep COAT running to receive their work.</p>'}${contributions.map(({ task: t, sub: s }, i) => `<article class="contribution"><div class="contribution-head"><label class="check-field"><input type="checkbox" data-select="${i}" ${s.status !== 'pending' ? 'disabled' : ''}><strong>${esc(s.contributor)}</strong></label><span class="muted">${s.application?.status === 'applied' ? 'Delivered' : s.status === 'pending' ? '' : esc(s.application?.status || s.status)}</span></div>${t.id !== task.id ? `<p class="scope-name">${esc(t.title)}</p>` : ''}<div data-review="${i}"></div>${s.note ? `<p>${esc(s.note)}</p>` : ''}${s.status === 'pending' ? `<button class="subtle" data-reject="${i}">Decline</button>` : ''}${s.application ? `<button class="subtle" data-operation="${s.application.operation_id}">View result</button>` : ''}</article>`).join('')}</div><div class="review-actions" id="compose-actions" ${contributions.some((c) => c.sub.status === 'pending') ? '' : 'hidden'}><button class="primary" id="preview" disabled>Preview selected</button></div><div id="plan" hidden></div>`;
  $('#refresh').onclick = loadOwner;
  if (connectionState.status === 'ready' && connectionState.url) {
    const url = new URL(connectionState.url);
    const local =
      ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname) || url.hostname.endsWith('.localhost');
    const warning = local
      ? 'This invitation opens only on this computer.'
      : task.kind === 'audio.record' && url.protocol !== 'https:'
        ? 'Recording on another device requires HTTPS. Choose Remote in Share or configure HTTPS on your network.'
        : '';
    if (warning) {
      const hint = document.createElement('p');
      hint.className = 'hint';
      hint.textContent = warning;
      $('.invitations', root).prepend(hint);
    }
  }
  root.querySelectorAll('[data-copy]').forEach((e) =>
    run(e, async () => {
      await updateConnection();
      if (connectionState.status !== 'ready') return connectDialog();
      const latest = await host('tasks/' + task.id);
      const invitation = latest.invitations.find((i) => i.id === e.dataset.copy && i.status === 'open');
      if (!invitation || latest.status !== 'open') return loadOwner();
      try {
        await navigator.clipboard.writeText(invitation.url);
      } catch {
        const row = e.closest('.invite-row');
        let field = row.querySelector('input');
        if (!field) {
          field = document.createElement('input');
          field.readOnly = true;
          field.setAttribute('aria-label', 'Invitation link to copy');
          row.append(field);
        }
        field.value = invitation.url;
        field.focus();
        field.select();
        return;
      }
      e.textContent = 'Copied';
      setTimeout(() => {
        if (e.isConnected) e.textContent = 'Copy invitation link';
      }, 1500);
    }),
  );
  root.querySelectorAll('[data-revoke]').forEach((e) =>
    run(e, async () => {
      await host('invitations/' + e.dataset.revoke + '/revoke', { method: 'POST', body: {} });
      await loadOwner();
    }),
  );
  run($('#invite'), async () => {
    await host('tasks/' + task.id + '/invitations', {
      method: 'POST',
      body: { label: $('#invite-name').value },
    });
    await loadOwner();
  });
  contributions.forEach(({ task: t, sub: s }, i) => {
    const review = mountReview(
      t,
      s,
      $(`[data-review="${i}"]`),
      helper(root, () => {
        savedPlan = null;
        $('#plan').hidden = true;
      }),
    );
    disposers.push(() => review.dispose?.());
    $(`[data-select="${i}"]`).onchange = (e) => {
      if (e.target.checked) selected.set(s.id, { task_id: t.id, submission_id: s.id, review });
      else selected.delete(s.id);
      $('#preview').disabled = !selected.size;
    };
  });
  root.querySelectorAll('[data-reject]').forEach((e) =>
    run(e, async () => {
      const { task: t, sub: s } = contributions[Number(e.dataset.reject)];
      await host(`tasks/${t.id}/submissions/${s.id}/review`, {
        method: 'POST',
        body: { decision: 'rejected' },
      });
      await loadOwner();
    }),
  );
  root
    .querySelectorAll('[data-operation]')
    .forEach((e) => run(e, async () => showPlan(await host('operations/' + e.dataset.operation))));
  run($('#preview'), async () => {
    const selections = [...selected.values()].map(({ task_id, submission_id, review }) => ({
      task_id,
      submission_id,
      options: review.options(),
    }));
    showPlan(await host('compositions', { method: 'POST', body: { selections } }));
  });
}
function showPlan(plan) {
  savedPlan = plan;
  $('#contributions').hidden = true;
  $('#compose-actions').hidden = true;
  $('.invitations', $('#detail')).hidden = true;
  $('#refresh').hidden = true;
  const root = $('#plan');
  root.hidden = false;
  const outputs = plan.outputs.map((output, index) => ({ ...output, index }));
  const session = outputs.find((output) => /\.sesx$/i.test(output.path));
  if (session) outputs.unshift(...outputs.splice(outputs.indexOf(session), 1));
  const outputRows = outputs
    .map((output) => {
      const split = Math.max(output.path.lastIndexOf('/'), output.path.lastIndexOf('\\'));
      const action =
        output === session ? 'Open session copy' : outputs.length === 1 ? 'Open result' : 'Open file';
      const button =
        plan.status === 'applied'
          ? `<button class="${output === outputs[0] ? 'primary' : ''}" data-open="${output.index}">${action}</button>`
          : '';
      return `<div><span><strong>${esc(output.path.slice(split + 1))}</strong><small>${esc(output.path.slice(0, split + 1))}</small></span>${button}</div>`;
    })
    .join('');
  root.innerHTML = `<div class="detail-head"><h3>${plan.status === 'prepared' ? 'Review the result' : plan.status === 'applied' ? 'Returned to your work' : 'Delivery needs attention'}</h3><button class="subtle" id="back-review">Back</button></div><div data-summary></div><div class="outputs">${outputRows}</div><div class="actions">${plan.status === 'prepared' ? '<button class="primary" id="accept">Accept and return</button>' : plan.status !== 'applied' ? '<button class="primary" id="recover">Resume delivery</button>' : ''}</div><details><summary>Details</summary><pre>${esc(JSON.stringify(plan.receipt || { outputs: plan.outputs }, null, 2))}</pre></details>`;
  renderPlan(plan, $('[data-summary]', root));
  $('#back-review').onclick = loadOwner;
  if ($('#accept'))
    run($('#accept'), async () => {
      const operation = await host('operations/' + plan.id + '/accept', { method: 'POST', body: {} });
      await loadOwner();
      showPlan(operation);
    });
  if ($('#recover'))
    run($('#recover'), async () => {
      const operation = await host('operations/' + plan.id + '/recover', { method: 'POST', body: {} });
      await loadOwner();
      showPlan(operation);
    });
  root
    .querySelectorAll('[data-open]')
    .forEach((e) =>
      run(e, () =>
        host('operations/' + plan.id + '/open', { method: 'POST', body: { index: Number(e.dataset.open) } }),
      ),
    );
}

async function guest() {
  connection.hidden = true;
  const base = '/api/v2/guest/' + guestToken;
  let draft = await readDraft(guestToken),
    task;
  try {
    task = await api(base);
  } catch (e) {
    if (!draft?.task) throw e;
    task = draft.task;
  }
  draft = draft || {
    key: uuid(),
    name: task.contributor || '',
    note: '',
    payload: null,
    uploads: {},
    status: 'draft',
  };
  draft.task = task;
  app.innerHTML = `<section class="guest-page"><header class="page-head"><h1>${esc(task.title)}</h1></header>${task.instructions ? `<p class="instructions">${esc(task.instructions)}</p>` : ''}<section class="panel"><div id="editor"></div><div class="contributor"><label class="field"><span>Your name (required)</span><input id="name" required maxlength="100" aria-describedby="name-error" autocomplete="name" value="${esc(draft.name)}"><span id="name-error" class="field-error" role="alert"></span></label><details class="optional-note" ${draft.note ? 'open' : ''}><summary>Add a note</summary><textarea id="note" aria-label="Note" rows="2">${esc(draft.note)}</textarea></details></div><div class="submission-actions"><p id="save-state" role="status" aria-atomic="true" tabindex="-1"></p><div class="actions"><button class="primary" id="send">Send contribution</button><button class="subtle" id="export">Save a copy</button></div></div><div id="recovery"></div><div id="receipt"></div></section></section>`;
  const root = $('.panel'),
    status = $('#save-state'),
    nameInput = $('#name'),
    nameError = $('#name-error'),
    isAudio = task.workspace === 'audio.record',
    isSubtitle = task.workspace === 'subtitle.cues',
    isFile = task.workspace === 'file.replace',
    needsInput = isAudio || isSubtitle || isFile;
  const sendLabel = isAudio ? 'Send recording' : isSubtitle ? sendTranslation : 'Send contribution';
  $('#send').textContent = sendLabel;
  function draftStatus() {
    if (!draft.payload || nameInput.hasAttribute('aria-invalid')) return 'Draft saved on this device.';
    return nameInput.value.trim()
      ? 'Draft saved on this device. Ready to send.'
      : 'Draft saved on this device. Add your name to send.';
  }
  let editor,
    busy = false,
    retryTimer,
    receiptTimer,
    writeQueue = Promise.resolve(),
    saveVersion = 0;
  const persist = () => {
    const snapshot = structuredClone(draft);
    writeQueue = writeQueue.catch(() => {}).then(() => saveDraft(guestToken, snapshot));
    return writeQueue;
  };
  const saved = async () => {
    if (!editor || busy || draft.status !== 'draft') return;
    const version = ++saveVersion;
    status.textContent = 'Saving draft…';
    if (needsInput) $('#send').disabled = !editor.ready();
    draft.name = $('#name').value;
    draft.note = $('#note').value;
    draft.editorState = editor.snapshot?.();
    try {
      draft.payload = editor.ready() ? editor.collect() : null;
    } catch {
      draft.payload = null;
    }
    try {
      await persist();
      if (version === saveVersion && draft.status === 'draft') status.textContent = draftStatus();
    } catch (e) {
      status.textContent = 'Not saved';
      error('Local saving failed. Use Save a copy before closing this page. ' + e.message, root);
    }
  };
  const h = helper(root, saved);
  h.newDraft = () => {
    ++saveVersion;
    draft.key = uuid();
    draft.uploads = {};
    draft.status = 'draft';
    draft.payload = null;
    draft.editorState = null;
    $('#send').disabled = true;
    status.textContent = '';
    persist().catch((e) => error(e.message, root));
    clearRecording(guestToken).catch((e) => error(e.message, root));
  };
  h.recordChunk = (part) => {
    const value = { key: guestToken + ':' + part.captureId + ':' + part.offset, token: guestToken, ...part };
    saveRecording(value).catch((e) => error('Recording backup failed: ' + e.message, root));
  };
  editor = mountEditor(task, $('#editor'), h);
  if (draft.payload) await editor.restore?.(draft.payload, draft.status === 'draft');
  if (draft.editorState != null) editor.restoreState?.(draft.editorState, draft.status === 'draft');
  if (needsInput) $('#send').disabled = !editor.ready();
  if (isSubtitle && draft.status === 'draft' && !editor.ready()) draft.payload = null;
  if (draft.status === 'draft' && (draft.payload || draft.editorState != null))
    status.textContent = draftStatus();
  nameInput.oninput = () => {
    if (nameInput.value.trim()) {
      nameInput.removeAttribute('aria-invalid');
      nameError.textContent = '';
    }
    saved();
  };
  $('#note').oninput = saved;
  async function receipts() {
    try {
      const values = (await api(base + '/receipts')).receipts;
      const latest = values.find((r) => r.id === draft.receipt?.id);
      if (latest && draft.status === 'submitted') {
        const message =
          latest.delivery === 'applied'
            ? 'Returned to the project'
            : latest.status === 'rejected'
              ? 'Declined by the owner'
              : latest.status === 'accepted'
                ? ['conflict', 'failed'].includes(latest.delivery)
                  ? 'Accepted. The owner needs to finish delivery.'
                  : 'Accepted by the owner. Delivery pending.'
                : 'Received by the owner. Awaiting review.';
        status.textContent = message;
        if (draft.receiptMessage !== message) {
          draft.receiptMessage = message;
          await persist();
        }
      }
    } catch {
      /* The saved receipt remains visible during a disconnection. */
    }
  }
  function submitted() {
    editor.lock(true);
    $('.contributor').hidden = true;
    $('#name').disabled = true;
    $('#note').disabled = true;
    $('#send').textContent = 'New contribution';
    $('#send').classList.replace('primary', 'subtle');
    $('#send').disabled = false;
    status.textContent = draft.receiptMessage || 'Received by the owner. Awaiting review.';
    status.classList.add('confirmed');
    receipts();
    if (!receiptTimer) receiptTimer = setInterval(receipts, 5000);
  }
  async function send() {
    if (busy) return;
    clearTimeout(retryTimer);
    if (draft.status === 'submitted') {
      draft = { ...draft, key: uuid(), uploads: {}, status: 'draft', receipt: null, receiptMessage: '' };
      clearInterval(receiptTimer);
      receiptTimer = null;
      status.classList.remove('confirmed');
      if (needsInput) {
        editor.reset();
        draft.payload = null;
        draft.editorState = null;
      }
      if (isSubtitle) {
        draft.note = '';
        $('#note').value = '';
        $('.optional-note').open = false;
      }
      status.textContent = '';
      editor.lock(false);
      $('.contributor').hidden = false;
      $('#name').disabled = false;
      $('#note').disabled = false;
      $('#send').textContent = sendLabel;
      $('#send').classList.replace('subtle', 'primary');
      $('#send').disabled = needsInput && !editor.ready();
      $('#receipt').textContent = '';
      await persist();
      return;
    }
    if (draft.status !== 'queued' && !editor.ready()) {
      error('Finish your contribution before sending.', root);
      return;
    }
    if (draft.status !== 'queued') {
      draft.name = nameInput.value.trim();
      draft.note = $('#note').value;
    }
    if (!draft.name) {
      nameInput.setAttribute('aria-invalid', 'true');
      nameError.textContent =
        'Enter your name to send ' + (isAudio ? 'this recording.' : 'this contribution.');
      if (status.textContent.startsWith('Draft saved')) status.textContent = draftStatus();
      nameInput.focus();
      return;
    }
    if (draft.status !== 'queued') draft.payload = editor.collect();
    busy = true;
    ++saveVersion;
    draft.status = 'queued';
    editor.lock(true);
    $('#send').disabled = true;
    $('#name').disabled = true;
    $('#note').disabled = true;
    error('', root);
    $('#send').textContent = 'Sending…';
    status.textContent = 'Waiting for the owner’s receipt…';
    let queued = false;
    try {
      await persist();
      queued = true;
      const assets = {};
      for (const [name, item] of Object.entries(draft.payload.assets || {})) {
        draft.uploads[name] ||= { id: uuid() };
        await persist();
        assets[name] = await upload(
          api,
          base,
          item,
          draft.uploads[name],
          persist,
          (f) => (status.textContent = `Sending ${Math.round(f * 100)}%`),
        );
      }
      draft.receipt = await api(base + '/submissions', {
        method: 'POST',
        body: {
          submission_key: draft.key,
          contributor: draft.name,
          note: draft.note,
          result: draft.payload.result,
          assets,
        },
      });
      draft.status = 'submitted';
      submitted();
      status.focus();
      try {
        await persist();
        if (isAudio) await clearRecording(guestToken);
      } catch {
        error('The owner received your work. This browser could not save the receipt locally.', root);
      }
    } catch (e) {
      if (queued && (!e.status || e.status >= 500)) {
        status.textContent = 'Queued on this device. Waiting for the owner’s receipt.';
        retryTimer = setTimeout(trySend, 5000);
        $('#send').textContent = 'Retry now';
      } else {
        draft.status = 'draft';
        editor.lock(false);
        $('#name').disabled = false;
        $('#note').disabled = false;
        $('#send').textContent = sendLabel;
        status.textContent = '';
        error(
          queued ? e.message : 'Could not save the draft for sending. Use Save a copy or try again.',
          root,
        );
        try {
          await persist();
          status.textContent = draftStatus();
        } catch {
          status.textContent = 'Draft could not be saved on this device.';
        }
      }
      $('#send').disabled = false;
    } finally {
      busy = false;
    }
  }
  function trySend() {
    return send().catch((e) => error(e.message, root));
  }
  $('#send').onclick = trySend;
  $('#export').onclick = async () => {
    try {
      let payload = draft.payload;
      const editorState = editor.snapshot?.();
      try {
        if (editor.ready()) payload = editor.collect();
      } catch {
        /* Preserve incomplete input in the local copy. */
      }
      if (!payload && editorState == null) return;
      const assets = {};
      for (const [name, item] of Object.entries(payload?.assets || {})) {
        assets[name] = await inlineAsset(item);
      }
      download(
        new Blob(
          [
            JSON.stringify(
              {
                contributor: $('#name').value,
                note: $('#note').value,
                result: payload?.result ?? null,
                editor_state: editorState,
                assets,
              },
              null,
              2,
            ),
          ],
          { type: 'application/json' },
        ),
        'coat-contribution.json',
      );
    } catch (e) {
      error(e.message, root);
    }
  };
  if (task.kind === 'audio.record' && !draft.payload) {
    const parts = await recordingParts(guestToken);
    if (parts.length) {
      const latest = parts.at(-1).captureId;
      const chunks = parts.filter((p) => p.captureId === latest);
      let length = 0;
      const valid = [];
      for (const part of chunks) {
        if (part.offset !== length) break;
        valid.push(part);
        length += part.samples.length;
      }
      if (length) {
        const samples = new Float32Array(length);
        for (const part of valid) samples.set(part.samples, part.offset);
        $('#recovery').innerHTML =
          '<p>A recording was interrupted. You can save the recovered audio and record a complete take.</p><button id="save-recovered">Save recovered audio</button>';
        $('#save-recovered').onclick = () =>
          download(new Blob([pcmWav(samples, valid[0].rate)], { type: 'audio/wav' }), 'coat-recovered.wav');
      }
    }
  }
  if (draft.status === 'submitted') submitted();
  else if (draft.status === 'queued') trySend();
  window.addEventListener('online', () => {
    if (draft.status === 'queued') trySend();
  });
  window.addEventListener('beforeunload', (e) => {
    if (busy) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
  disposers.push(() => {
    editor.dispose?.();
    clearTimeout(retryTimer);
    clearInterval(receiptTimer);
  });
}

function openSource(path) {
  const suffix = path.split('.').pop().toLowerCase();
  const matching = workflows.filter((w) => w.extensions.includes(suffix));
  return createSource(path, matching.length === 1 ? matching[0].extension : undefined);
}

async function boot() {
  if (guestToken) return guest();
  if (!ownerToken) {
    connection.hidden = true;
    app.innerHTML =
      '<section class="panel empty"><h1>Open your invitation.</h1><p>To start a workspace on this computer, run <code>coat start</code>.</p></section>';
    return;
  }
  connection.onclick = () => connectDialog().catch((e) => error(e.message));
  const catalog = await host('adapters');
  const latest = new Map();
  for (const w of catalog.workflows || []) {
    if (!latest.has(w.kind) || latest.get(w.kind).version < w.version) latest.set(w.kind, w);
  }
  for (const w of latest.values()) {
    workflows.push({ ...w, extension: { kind: w.kind, version: w.version } });
    labels[w.kind] = w.action;
  }
  await loadOwner();
  if (catalog.unavailable?.length)
    error('Could not load installed extensions: ' + catalog.unavailable.join(', '));
  if (initialSource) await openSource(initialSource);
  refreshTimer = setInterval(async () => {
    try {
      await updateConnection();
      if (view === 'tasks' && !selected.size && !savedPlan) {
        const incoming = (await host('tasks')).tasks;
        const signature = (items) =>
          JSON.stringify(
            items.map((t) => [
              t.id,
              t.status,
              t.submissions.map((s) => [s.id, s.status, s.application?.status]),
            ]),
          );
        if (signature(incoming) !== signature(tasks)) {
          tasks = incoming;
          renderOwner();
        }
      }
    } catch {
      connection.textContent = 'Disconnected';
    }
  }, 5000);
}
boot().catch((e) => error(e.message));
