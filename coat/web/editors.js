import { mountAudioEditor, mountAudioReview } from './audio-workspace.js';
export const esc = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  );
export const labels = {
  'image.replace': 'Image replacement',
  'pptx.replace': 'Presentation revision',
  'pdf.replace': 'PDF revision',
  'docx.text': 'Word text',
  'idml.text': 'InDesign copy',
  'text.replace': 'Passage',
  'json.fields': 'Fields',
  'audio.record': 'Recording',
  'csv.cells': 'Table',
  'xlsx.cells': 'Workbook',
  'subtitle.cues': 'Subtitles',
  'image.annotate': 'Image',
};
const pretty = (value) => (typeof value === 'string' ? value : JSON.stringify(value, null, 2));

function fields(task, root, h) {
  const list = task.context.fields;
  root.innerHTML = list
    .map((f, i) => {
      const schema = f.schema;
      const input = schema.enum
        ? `<select id="f${i}">${schema.enum.map((v, n) => `<option value="${n}">${esc(pretty(v))}</option>`).join('')}</select>`
        : schema.type === 'boolean'
          ? `<input id="f${i}" type="checkbox">`
          : ['number', 'integer'].includes(schema.type)
            ? `<input id="f${i}" type="number" step="${schema.type === 'integer' ? '1' : 'any'}">`
            : schema.type === 'null'
              ? `<input id="f${i}" value="null" readonly>`
              : `<textarea id="f${i}" rows="3"></textarea>`;
      return `<label class="field ${schema.type === 'boolean' ? 'check-field' : ''}" for="f${i}"><span>${esc(f.label || f.path)}</span>${input}</label>`;
    })
    .join('');
  function restore(result) {
    list.forEach((f, i) => {
      const input = root.querySelector('#f' + i),
        value = result?.values?.[f.path] ?? f.value;
      if (f.schema.enum)
        input.value = String(f.schema.enum.findIndex((v) => JSON.stringify(v) === JSON.stringify(value)));
      else if (f.schema.type === 'boolean') input.checked = value;
      else input.value = value === null ? 'null' : value;
    });
  }
  function collect() {
    const values = Object.create(null);
    list.forEach((f, i) => {
      const input = root.querySelector('#f' + i),
        s = f.schema;
      let value = s.enum
        ? s.enum[Number(input.value)]
        : s.type === 'boolean'
          ? input.checked
          : s.type === 'null'
            ? null
            : input.value;
      if (['number', 'integer'].includes(s.type)) {
        if (input.value === '') throw new Error('Enter a number for ' + (f.label || f.path));
        value = Number(input.value);
        if (!Number.isFinite(value) || (s.type === 'integer' && !Number.isInteger(value)))
          throw new Error('Check ' + (f.label || f.path));
      }
      values[f.path] = value;
    });
    return { result: { values }, assets: {} };
  }
  root.addEventListener('input', h.changed);
  root.addEventListener('change', h.changed);
  restore();
  return {
    collect,
    restore: (d) => restore(d.result),
    snapshot: () =>
      list.map((f, i) => {
        const e = root.querySelector('#f' + i);
        return { value: e.value, checked: e.checked };
      }),
    restoreState: (values) =>
      values.forEach((v, i) => {
        const e = root.querySelector('#f' + i);
        e.value = v.value;
        e.checked = v.checked;
      }),
    ready: () => true,
    lock: (v) => root.querySelectorAll('input,textarea,select').forEach((e) => (e.disabled = v)),
  };
}

const chinese = navigator.languages.some((lang) => /^zh(?:-|$)/i.test(lang));
export const sendTranslation = chinese ? '发送译文' : 'Send translation';

function subtitles(task, root, h) {
  const cues = task.context.cues;
  const label = chinese ? '译文' : 'Your translation';
  root.innerHTML = cues
    .map(
      (cue, i) => `
    <div class="subtitle-cue">
      <small id="timing-${i}">${esc(cue.start)} → ${esc(cue.end)}</small>
      <p id="original-${i}" dir="auto">${esc(cue.text)}</p>
      <label class="field" for="f${i}"><span lang="${chinese ? 'zh' : 'en'}">${label}</span>
        <textarea id="f${i}" rows="3" required dir="auto" aria-describedby="original-${i} timing-${i}"></textarea>
      </label>
    </div>`,
    )
    .join('');
  const inputs = [...root.querySelectorAll('textarea')];
  const values = () => Object.fromEntries(cues.map((cue, i) => [cue.id, inputs[i].value]));
  function fill(translations = {}, discardLegacyDefaults = false) {
    cues.forEach((cue, i) => {
      const text = translations[cue.id] ?? '';
      inputs[i].value = discardLegacyDefaults && text === cue.text ? '' : text;
    });
  }
  root.addEventListener('input', h.changed);
  return {
    ready: () => inputs.every((input) => input.value.trim() !== ''),
    collect: () => ({ result: { values: values() }, assets: {} }),
    snapshot: () => ({ translations: values() }),
    restore: (payload, editable) => fill(payload.result.values, editable),
    restoreState: (state, editable) => {
      if (Array.isArray(state)) {
        // Older drafts used editable originals as their initial field values.
        fill(Object.fromEntries(cues.map((cue, i) => [cue.id, state[i]?.value])), editable);
      } else fill(state.translations);
    },
    reset: () => fill(),
    lock: (locked) => inputs.forEach((input) => (input.disabled = locked)),
  };
}

function annotation(task, root, h) {
  let annotations = [],
    imageURL,
    anchor;
  root.innerHTML = `<div class="annotation-image"><img alt="Shared image"><svg aria-label="Annotation regions"></svg></div><div class="actions"><button type="button" data-add>Add region</button></div><div data-regions></div>`;
  const img = root.querySelector('img'),
    svg = root.querySelector('svg');
  svg.setAttribute('viewBox', `0 0 ${task.context.width} ${task.context.height}`);
  function draw() {
    svg.innerHTML = annotations
      .map(
        (a, i) =>
          `<rect x="${a.x}" y="${a.y}" width="${a.width}" height="${a.height}"></rect><text x="${a.x + 4}" y="${a.y + 18}">${i + 1}</text>`,
      )
      .join('');
    root.querySelector('[data-regions]').innerHTML = annotations
      .map(
        (a, i) =>
          `<div class="region"><label class="field"><span>Region ${i + 1}</span><textarea data-label="${i}" rows="2">${esc(a.label)}</textarea></label><div class="coordinates">${['x', 'y', 'width', 'height'].map((k) => `<label>${k}<input type="number" data-coordinate="${k}" data-index="${i}" value="${a[k]}" min="${['width', 'height'].includes(k) ? 1 : 0}"></label>`).join('')}<button type="button" data-remove="${i}" aria-label="Remove region ${i + 1}">Remove</button></div></div>`,
      )
      .join('');
    root.querySelectorAll('[data-label]').forEach(
      (e) =>
        (e.oninput = () => {
          annotations[Number(e.dataset.label)].label = e.value;
          h.changed();
        }),
    );
    root.querySelectorAll('[data-coordinate]').forEach(
      (e) =>
        (e.onchange = () => {
          const a = annotations[Number(e.dataset.index)],
            k = e.dataset.coordinate;
          a[k] = Math.max(['width', 'height'].includes(k) ? 1 : 0, Number(e.value) || 0);
          a.x = Math.min(a.x, task.context.width - 1);
          a.y = Math.min(a.y, task.context.height - 1);
          a.width = Math.min(a.width, task.context.width - a.x);
          a.height = Math.min(a.height, task.context.height - a.y);
          draw();
          h.changed();
        }),
    );
    root.querySelectorAll('[data-remove]').forEach(
      (e) =>
        (e.onclick = () => {
          annotations.splice(Number(e.dataset.remove), 1);
          draw();
          h.changed();
        }),
    );
  }
  const point = (e) => {
    const b = svg.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(task.context.width, ((e.clientX - b.left) * task.context.width) / b.width)),
      y: Math.max(0, Math.min(task.context.height, ((e.clientY - b.top) * task.context.height) / b.height)),
    };
  };
  svg.onpointerdown = (e) => {
    anchor = point(e);
    svg.setPointerCapture(e.pointerId);
  };
  svg.onpointerup = (e) => {
    if (!anchor) return;
    const end = point(e),
      a = {
        x: Math.round(Math.min(anchor.x, end.x)),
        y: Math.round(Math.min(anchor.y, end.y)),
        width: Math.round(Math.abs(end.x - anchor.x)),
        height: Math.round(Math.abs(end.y - anchor.y)),
        label: '',
      };
    anchor = null;
    if (a.width < 2 || a.height < 2) return;
    annotations.push(a);
    draw();
    h.changed();
    root.querySelector('[data-regions] textarea:last-of-type')?.focus();
  };
  root.querySelector('[data-add]').onclick = () => {
    annotations.push({
      x: 0,
      y: 0,
      width: Math.max(1, Math.round(task.context.width / 4)),
      height: Math.max(1, Math.round(task.context.height / 4)),
      label: '',
    });
    draw();
    h.changed();
  };
  h.api(task.assets.find((a) => a.id === 'image').url)
    .then((r) => r.blob())
    .then((blob) => {
      imageURL = URL.createObjectURL(blob);
      img.src = imageURL;
    })
    .catch((e) => h.error(e.message));
  return {
    snapshot: () => structuredClone(annotations),
    restoreState: (value) => {
      annotations = structuredClone(value);
      draw();
    },
    collect: () => ({ result: { annotations: structuredClone(annotations) }, assets: {} }),
    restore: (d) => {
      annotations = structuredClone(d.result.annotations);
      draw();
    },
    ready: () => annotations.length > 0 && annotations.every((a) => a.label.trim()),
    lock: (v) => {
      root.querySelectorAll('input,textarea,button').forEach((e) => (e.disabled = v));
      svg.style.pointerEvents = v ? 'none' : '';
    },
    dispose: () => {
      if (imageURL) URL.revokeObjectURL(imageURL);
    },
  };
}

function fileLink(root, asset, filename, h) {
  const link = root.querySelector('a');
  const img = root.querySelector('img');
  let url,
    disposed = false;
  h.api(asset.url)
    .then((r) => r.blob())
    .then((blob) => {
      if (disposed) return;
      url = URL.createObjectURL(blob);
      link.href = url;
      link.download = filename;
      if (img) img.src = url;
    })
    .catch((e) => {
      if (!disposed) h.error(e.message);
    });
  return () => {
    disposed = true;
    if (url) URL.revokeObjectURL(url);
  };
}

function fileEditor(task, root, h) {
  const { name, suffix, media_type, max_bytes, description } = task.context;
  const image = media_type.startsWith('image/');
  root.innerHTML = `<div class="original-file">${image ? '<img class="source-image" alt="Original image">' : ''}<a>Download original · ${esc(name)}</a><p class="muted">${esc(description)}</p></div><label class="field"><span>${image ? 'Replacement image' : 'Revised file'} · ${esc(suffix)} · up to 24 MiB</span><input type="file" accept="${esc(media_type)},${esc(suffix)}" aria-describedby="file-status"></label><p id="file-status" role="status"></p>`;
  const dispose = fileLink(
    root,
    task.assets.find((a) => a.id === 'original'),
    name,
    h,
  );
  const input = root.querySelector('input'),
    status = root.querySelector('#file-status');
  let item;
  function reset() {
    item = null;
    input.value = '';
    status.textContent = '';
  }
  input.onchange = () => {
    const file = input.files[0];
    h.newDraft();
    item = null;
    const ext = file?.name.split('.').pop().toLowerCase();
    const allowed = media_type === 'image/jpeg' ? ['jpg', 'jpeg'] : [suffix.slice(1)];
    if (file && allowed.includes(ext) && file.size > 0 && file.size <= max_bytes) {
      item = { blob: file, filename: file.name, media_type };
      status.textContent = '';
      input.removeAttribute('aria-invalid');
    } else {
      status.textContent = 'Choose a ' + suffix + ' file between 1 byte and 24 MiB.';
      input.setAttribute('aria-invalid', 'true');
    }
    h.changed();
  };
  return {
    ready: () => Boolean(item),
    collect: () => ({ result: { file: 'revision' }, assets: { revision: item } }),
    restore: (d) => {
      item = d.assets.revision;
      const files = new DataTransfer();
      files.items.add(new File([item.blob], item.filename, { type: media_type }));
      input.files = files.files;
      status.textContent = '';
    },
    reset,
    dispose,
    lock: (v) => {
      input.disabled = v;
    },
  };
}

export function mountEditor(task, root, h) {
  if (task.workspace === 'file.replace') return fileEditor(task, root, h);
  if (task.workspace === 'audio.record') return mountAudioEditor(task, root, h);
  if (task.workspace === 'subtitle.cues') return subtitles(task, root, h);
  if (['json.fields', 'csv.cells'].includes(task.workspace)) return fields(task, root, h);
  if (task.workspace === 'image.annotate') return annotation(task, root, h);
  const text = task.workspace === 'text.replace';
  root.innerHTML = `<label class="field"><span>${text ? 'Your revision' : 'Your JSON result'}</span><textarea rows="14" class="prose" aria-label="${text ? 'Your revision' : 'Your JSON result'}"></textarea></label>`;
  const input = root.querySelector('textarea');
  input.value = text ? task.context.text : '{}';
  input.oninput = h.changed;
  return {
    snapshot: () => input.value,
    restoreState: (value) => (input.value = value),
    ready: () => true,
    collect: () => ({ result: text ? { replacement: input.value } : JSON.parse(input.value), assets: {} }),
    restore: (d) => (input.value = text ? d.result.replacement : JSON.stringify(d.result, null, 2)),
    lock: (v) => (input.disabled = v),
  };
}

export function comparison(before, after) {
  return `<div class="comparison"><div class="before"><div class="comparison-label">Original</div><div class="prose-text">${esc(pretty(before))}</div></div><div><div class="comparison-label">Contribution</div><div class="prose-text">${esc(pretty(after))}</div></div></div>`;
}
export function renderPlan(plan, root) {
  const summary = plan.summary;
  if (summary.action === 'Return revised file')
    root.textContent = `Return the reviewed ${summary.file} as a new file · ${summary.after}.`;
  else if (summary.changes)
    root.innerHTML = summary.changes
      .map(
        (c) =>
          `<div class="change">${c.path ? `<p class="scope-name">${esc(c.path)}</p>` : ''}${comparison(c.before, c.after)}</div>`,
      )
      .join('');
  else if ('before' in summary) root.innerHTML = comparison(summary.before, summary.after);
  else if (summary.action === 'Return recording')
    root.textContent =
      summary.start_seconds === undefined
        ? `Export the ${summary.duration_seconds} s recording as a WAV file.`
        : `${summary.duration_seconds} s recording at ${summary.start_seconds.toFixed(3)} s in the session copy.`;
  else if (summary.recordings)
    root.innerHTML = summary.recordings
      .map(
        (r) => `<p>${esc(r.contributor)} <span class="muted">at ${r.start_seconds.toFixed(3)} s</span></p>`,
      )
      .join('');
  else if (summary.annotations)
    root.innerHTML = summary.annotations
      .map(
        (a) =>
          `<p>${esc(a.label)} <span class="muted">${esc(a.contributor || '')} · (${a.x}, ${a.y})</span></p>`,
      )
      .join('');
  else root.innerHTML = `<pre>${esc(JSON.stringify(summary, null, 2))}</pre>`;
}
export function mountReview(task, submission, root, h) {
  if (task.workspace === 'file.replace') {
    const image = task.context.media_type.startsWith('image/');
    const sides = [
      ['Original', task.assets.find((a) => a.id === 'original'), task.context.name],
      ['Contribution', submission.assets.find((a) => a.id === 'revision'), 'Revised-' + task.context.name],
    ];
    root.innerHTML =
      '<div class="comparison">' +
      sides
        .map(
          ([label, asset]) =>
            `<div class="file-side"><p class="comparison-label">${label}</p>${image ? '<img class="source-image" alt="' + label + ' image">' : ''}<a>Download ${label.toLowerCase()}</a><p class="muted">${Math.ceil(asset.size / 1024)} KiB</p></div>`,
        )
        .join('') +
      '</div>';
    const disposers = sides.map(([, asset, name], i) =>
      fileLink(root.querySelectorAll('.file-side')[i], asset, name, h),
    );
    return { options: () => ({}), dispose: () => disposers.forEach((dispose) => dispose()) };
  }
  if (task.kind === 'audio.record') return mountAudioReview(task, submission, root, h);
  if (task.kind === 'image.annotate') {
    let imageURL;
    const annotations = submission.result.annotations;
    root.innerHTML = `<div class="annotation-image"><img alt="Reviewed image"><svg aria-label="Annotation regions" viewBox="0 0 ${task.context.width} ${task.context.height}">${annotations.map((a, i) => `<rect x="${a.x}" y="${a.y}" width="${a.width}" height="${a.height}"></rect><text x="${a.x + 4}" y="${a.y + 18}">${i + 1}</text>`).join('')}</svg></div><ol>${annotations.map((a) => `<li>${esc(a.label)}</li>`).join('')}</ol>`;
    h.api(task.assets.find((a) => a.id === 'image').url)
      .then((r) => r.blob())
      .then((blob) => {
        if (!root.isConnected) return;
        imageURL = URL.createObjectURL(blob);
        root.querySelector('img').src = imageURL;
      })
      .catch((e) => h.error(e.message));
    return {
      options: () => ({}),
      dispose: () => {
        if (imageURL) URL.revokeObjectURL(imageURL);
      },
    };
  }
  if (task.kind === 'text.replace')
    root.innerHTML = comparison(task.context.text, submission.result.replacement);
  else if (submission.result.values) {
    const fields =
      task.context.fields ||
      task.context.cues.map((c) => ({ path: c.id, value: c.text, label: c.start + ' → ' + c.end }));
    root.innerHTML = fields
      .map(
        (f) =>
          `<div class="change"><p class="scope-name">${esc(f.label || f.path)}</p>${comparison(f.value, submission.result.values[f.path])}</div>`,
      )
      .join('');
  } else root.innerHTML = `<pre>${esc(JSON.stringify(submission.result, null, 2))}</pre>`;
  return { options: () => ({}) };
}
