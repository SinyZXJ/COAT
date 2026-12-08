// The audio workspace owns device resources; the application owns submissions.
const icon =
  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8"/></svg>';
const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const asset = (list, id) =>
  (list || []).find((a) => (a.id || a.name || a.asset_id) === id || a.url?.endsWith('/' + id));

export function audioSummary(context) {
  return `${context.bars} ${context.bars === 1 ? 'bar' : 'bars'} · ${context.bpm} BPM · ${context.duration_seconds < 60 ? context.duration_seconds.toFixed(1) + ' s' : fmt(context.duration_seconds)}`;
}

export async function mountAudioContext(task, root, h) {
  root.innerHTML = `<div class="stats"><div class="stat"><strong>${h.esc(task.context.bars)}</strong><span class="meta-label">BARS</span></div><div class="stat"><strong>${h.esc(task.context.bpm)}</strong><span class="meta-label">BPM</span></div><div class="stat"><strong>${fmt(task.context.duration_seconds)}</strong><span class="meta-label">DURATION</span></div></div><label class="field"><span>Shared guide${task.demo ? ' · synthetic demo' : ''}</span><audio controls preload="metadata"></audio></label>`;
  const guide = asset(task.assets, 'guide.wav');
  if (!guide) throw new Error('The task has no guide.wav asset.');
  const blob = await (await h.api(guide.url)).blob();
  if (!root.isConnected) return () => {};
  const url = URL.createObjectURL(blob);
  root.querySelector('audio').src = url;
  return () => URL.revokeObjectURL(url);
}

export function mountAudioEditor(task, root, h) {
  const g = {
    task: task.context,
    phase: 'loading',
    take: null,
    sources: [],
    locked: false,
    disposed: false,
    guideUrl: '',
    deviceInfo: '',
  };
  const $ = (s) => root.querySelector(s);
  root.innerHTML = `<div class="guide-preview"><div class="section-title"><h3>Guide</h3><span class="meta-label">${h.esc(audioSummary(g.task))}</span></div><audio id="guest-guide" controls preload="auto"></audio><p class="hint">Use headphones. Only your microphone is recorded.</p></div><div id="record-area"></div><div id="take-area"></div>`;
  $('#guest-guide').onplay = (event) => {
    if (['counting', 'recording'].includes(g.phase)) event.currentTarget.pause();
  };
  function render() {
    if (g.disposed) return;
    const running = ['counting', 'recording'].includes(g.phase),
      busy = ['loading', 'preparing'].includes(g.phase) || g.locked;
    const label = running
      ? 'Cancel this take'
      : g.take
        ? 'Record another take'
        : g.ctx
          ? 'Start recording'
          : 'Prepare microphone';
    const count = g.task.count_in_bars ?? 1;
    $('.guide-preview .hint').hidden = !!g.take || g.locked;
    $('#record-area').hidden = g.locked || !!g.take;
    $('#record-area').innerHTML =
      `<div class="record-stage ${g.take ? 'has-take' : ''}"><h2 class="record-status" id="record-status">${g.phase === 'loading' ? 'Loading the guide…' : g.phase === 'preparing' ? 'Opening your microphone…' : running ? 'Listen for your cue.' : g.take ? '' : 'Record your part'}</h2><p class="record-instruction" id="record-instruction">${g.take ? '' : `${count ? `${count} ${count === 1 ? 'bar' : 'bars'} of count-in. ` : ''}Recording begins with the guide and stops automatically.`}</p>${running ? '<div class="counter" id="record-counter">Ready</div>' : ''}<button class="record-control ${running ? 'active' : ''}" id="record-button" aria-label="${label}" ${busy ? 'disabled' : ''}>${running ? '■' : icon}</button><span class="record-action-label">${label}</span>${g.ctx ? '<div class="meter-row"><span>INPUT</span><div class="meter"><div class="meter-fill" id="meter-fill"></div></div><span id="meter-label">LIVE</span></div>' : ''}${running ? '<div class="timeline"><div class="timeline-fill" id="capture-progress"></div></div><div class="timeline-labels"><span>GUIDE START</span><span id="capture-time">0:00</span><span>END OF SECTION</span></div>' : ''}${g.deviceInfo ? `<details><summary>Recording details</summary><p class="device-info">${h.esc(g.deviceInfo)}</p></details>` : ''}</div>`;
    const action = () => {
      if (g.locked) return;
      if (running) abort('Recording cancelled. You can start again.');
      else if (g.ctx) start();
      else prepare();
    };
    $('#record-button').onclick = action;
    $('#take-area').innerHTML = g.take
      ? `<div class="take-preview"><div class="section-title"><h3 id="take-heading" tabindex="-1">Your take</h3><span class="meta-label">${(g.take.length / g.task.sample_rate).toFixed(2)} s</span></div><audio controls src="${h.esc(g.take.url)}"></audio><div class="take-tools">${g.locked ? '' : `<button class="subtle" data-retake ${busy ? 'disabled' : ''}>Record another take</button>`}<a class="button subtle small" href="${h.esc(g.take.url)}" download="coat-dry-take.wav">Download WAV</a></div></div>`
      : '';
    const retake = $('[data-retake]');
    if (retake)
      retake.onclick = async () => {
        retake.disabled = true;
        if (!g.ctx) await prepare();
        if (g.ctx && !g.locked) await start();
        else render();
      };
  }
  function stopSources() {
    for (const source of g.sources) {
      try {
        source.stop();
      } catch {}
      source.disconnect();
    }
    g.sources = [];
  }
  function release() {
    const ctx = g.ctx;
    g.ctx = null;
    if (g.worklet) {
      g.worklet.port.onmessage = null;
      g.worklet.onprocessorerror = null;
      g.worklet.port.postMessage({ type: 'cancel' });
      g.worklet.disconnect();
    }
    g.mic?.disconnect();
    for (const track of g.stream?.getTracks() || []) {
      track.onended = null;
      track.onmute = null;
      track.stop();
    }
    if (ctx) {
      ctx.onstatechange = null;
      ctx.close().catch(() => {});
    }
    g.stream = null;
    g.worklet = null;
    g.mic = null;
    g.deviceInfo = '';
  }
  function abort(message, releaseDevice = false) {
    if (g.disposed) return;
    cancelAnimationFrame(g.animation);
    stopSources();
    g.worklet?.port.postMessage({ type: 'cancel' });
    if (releaseDevice) release();
    g.phase = g.take ? 'recorded' : g.ctx ? 'ready' : 'initial';
    render();
    h.error(message);
  }
  async function prepare() {
    h.error('');
    if (!isSecureContext) {
      h.error('Microphone access requires HTTPS. A localhost link works only on the server computer.');
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext || !window.AudioWorkletNode) {
      h.error(
        'This browser needs AudioWorklet support. Use a current Chrome, Edge, Firefox, or Safari browser.',
      );
      return;
    }
    g.phase = 'preparing';
    render();
    let stream, ctx;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: false,
        audio: {
          channelCount: { ideal: 1 },
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      if (g.disposed || g.locked) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      ctx = new AudioContext({ sampleRate: g.task.sample_rate, latencyHint: 'interactive' });
      await ctx.resume();
      if (ctx.sampleRate !== g.task.sample_rate)
        throw new Error(
          `This device opened at ${ctx.sampleRate} Hz; the task requires ${g.task.sample_rate} Hz. Try another device or browser.`,
        );
      await ctx.audioWorklet.addModule('/recorder-worklet.js');
      const buffer = await ctx.decodeAudioData(g.guideBytes.slice(0));
      if (g.disposed || g.locked) {
        stream.getTracks().forEach((t) => t.stop());
        await ctx.close();
        return;
      }
      const worklet = new AudioWorkletNode(ctx, 'coat-recorder', {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        outputChannelCount: [1],
      });
      const mic = ctx.createMediaStreamSource(stream);
      mic.connect(worklet).connect(ctx.destination);
      const track = stream.getAudioTracks()[0],
        settings = track.getSettings(),
        flags = ['echoCancellation', 'noiseSuppression', 'autoGainControl'];
      const enabled = flags.filter((k) => settings[k] === true),
        unknown = flags.filter((k) => settings[k] === undefined);
      g.deviceInfo =
        `${track.label || 'Microphone'} · ${ctx.sampleRate} Hz. ` +
        (enabled.length
          ? `Browser reports processing enabled: ${enabled.join(', ')}.`
          : unknown.length
            ? 'Processing was requested off; not every setting is reported.'
            : 'Browser reports echo cancellation, noise suppression, and automatic gain off.') +
        ' Device latency is not automatically corrected.';
      Object.assign(g, { ctx, stream, buffer, worklet, mic, phase: 'ready' });
      worklet.port.onmessage = onMessage;
      worklet.onprocessorerror = () =>
        abort('The recording processor stopped. Prepare your microphone and record again.', true);
      ctx.onstatechange = () => {
        if (g.ctx === ctx && ctx.state !== 'running' && ['counting', 'recording'].includes(g.phase))
          abort('Audio was interrupted. This take was discarded. Keep the page active and try again.', true);
      };
      track.onended = () => abort('The microphone disconnected. Prepare your microphone again.', true);
      track.onmute = () => {
        if (['counting', 'recording'].includes(g.phase))
          abort('Microphone input was interrupted. This take was discarded.', true);
      };
      render();
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop());
      ctx?.close().catch(() => {});
      if (g.disposed) return;
      g.phase = 'initial';
      render();
      h.error(
        e.name === 'NotAllowedError'
          ? 'Microphone access was blocked. Allow it in browser site settings and try again.'
          : e.name === 'NotFoundError'
            ? 'No microphone was found. Connect one and try again.'
            : e.name === 'NotReadableError'
              ? 'The microphone could not be opened. Check other apps using it.'
              : e.message,
      );
    }
  }
  function click(high) {
    const ctx = g.ctx,
      n = Math.round(ctx.sampleRate * 0.045),
      buffer = ctx.createBuffer(1, n, ctx.sampleRate),
      samples = buffer.getChannelData(0);
    for (let i = 0; i < n; i++)
      samples[i] =
        Math.sin((i / ctx.sampleRate) * Math.PI * 2 * (high ? 1200 : 850)) *
        0.25 *
        Math.exp(-i / (ctx.sampleRate * 0.008));
    return buffer;
  }
  async function start() {
    if (g.starting || g.locked) return;
    g.starting = true;
    $('#record-button').disabled = true;
    h.error('');
    try {
      await g.ctx.resume();
      if (g.disposed || g.locked) return;
      const track = g.stream.getAudioTracks()[0];
      if (g.ctx.state !== 'running' || track.readyState !== 'live' || track.muted)
        throw new Error('The microphone is not delivering audio. Prepare it again.');
      root.querySelectorAll('audio').forEach((a) => a.pause());
      if (g.take) {
        URL.revokeObjectURL(g.take.url);
        g.take = null;
      }
      h.newDraft();
      const sr = g.ctx.sampleRate,
        beat = 60 / g.task.bpm,
        beats = g.task.beats_per_bar * (g.task.count_in_bars ?? 1);
      g.countStart = Math.ceil((g.ctx.currentTime + 0.3) * sr) / sr;
      g.startFrame = Math.round((g.countStart + beats * beat) * sr);
      g.length = Math.round(g.task.duration_seconds * sr);
      g.captureId = crypto.randomUUID();
      g.worklet.port.postMessage({
        type: 'arm',
        startFrame: g.startFrame,
        length: g.length,
        captureId: g.captureId,
      });
      const clicks = [click(true), click(false)];
      for (let i = 0; i < beats; i++) {
        const source = g.ctx.createBufferSource();
        source.buffer = clicks[i % g.task.beats_per_bar === 0 ? 0 : 1];
        source.connect(g.ctx.destination);
        source.start(g.countStart + i * beat);
        g.sources.push(source);
      }
      const guide = g.ctx.createBufferSource();
      guide.buffer = g.buffer;
      guide.connect(g.ctx.destination);
      guide.start(g.startFrame / sr, 0, g.task.duration_seconds);
      g.sources.push(guide);
      g.phase = 'counting';
      render();
      g.animation = requestAnimationFrame(tick);
    } catch (e) {
      abort(e.message, true);
    } finally {
      g.starting = false;
    }
  }
  function tick() {
    if (g.disposed || !g.ctx || !['counting', 'recording'].includes(g.phase)) return;
    const now = g.ctx.currentTime,
      start = g.startFrame / g.ctx.sampleRate,
      remaining = Math.max(0, start + g.task.duration_seconds - now);
    if (now >= start && g.phase === 'counting') {
      g.phase = 'recording';
      $('#record-status').textContent = 'Your part starts here.';
      $('#record-instruction').textContent = 'Recording your microphone. Stay with the guide.';
    }
    $('#record-counter').textContent =
      now < g.countStart
        ? 'Ready'
        : now < start
          ? String((Math.floor((now - g.countStart) / (60 / g.task.bpm)) % g.task.beats_per_bar) + 1)
          : fmt(Math.ceil(remaining));
    $('#capture-progress').style.width =
      `${Math.max(0, Math.min(100, ((now - start) / g.task.duration_seconds) * 100))}%`;
    $('#capture-time').textContent = fmt(Math.max(0, Math.min(g.task.duration_seconds, now - start)));
    g.animation = requestAnimationFrame(tick);
  }
  function onMessage({ data }) {
    if (g.disposed) return;
    if (data.type === 'meter') {
      const fill = $('#meter-fill');
      if (fill) fill.style.width = `${Math.min(100, Math.sqrt(data.rms) * 160)}%`;
      const label = $('#meter-label');
      if (label) label.textContent = data.peak > 0.98 ? 'PEAK' : data.rms < 0.003 ? 'LOW' : 'LIVE';
      return;
    }
    if (data.captureId !== g.captureId) return;
    if (data.type === 'chunk') {
      h.recordChunk?.({
        captureId: data.captureId,
        offset: data.offset,
        samples: data.samples,
        rate: g.task.sample_rate,
      });
      return;
    }
    if (data.type === 'error') {
      abort(data.message);
      return;
    }
    if (data.type === 'complete' && ['counting', 'recording'].includes(g.phase)) {
      cancelAnimationFrame(g.animation);
      if (data.startFrame !== g.startFrame || data.length !== g.length) {
        abort('The recording clock did not match the guide. Please record again.');
        return;
      }
      stopSources();
      const bytes = pcmWav(data.samples, g.ctx.sampleRate);
      g.take = {
        bytes,
        length: data.length,
        url: URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' })),
        timing: {
          method: 'audio-worklet-shared-frame-clock',
          sample_rate: g.ctx.sampleRate,
          guide_start_frame: data.startFrame,
        },
      };
      g.phase = 'recorded';
      release();
      render();
      h.changed();
      $('#take-heading').focus();
    }
  }
  render();
  (async () => {
    try {
      const guide = asset(task.assets, 'guide.wav');
      if (!guide) throw new Error('The task has no guide.wav asset.');
      g.guideBytes = await (await h.api(guide.url)).arrayBuffer();
      if (g.disposed) return;
      g.guideUrl = URL.createObjectURL(new Blob([g.guideBytes], { type: 'audio/wav' }));
      $('#guest-guide').src = g.guideUrl;
      g.phase = g.take ? 'recorded' : 'initial';
      render();
    } catch (e) {
      h.error(e.message);
    }
  })();
  return {
    ready: () => !!g.take,
    reset: () => {
      if (g.take) URL.revokeObjectURL(g.take.url);
      g.take = null;
      g.phase = 'initial';
      render();
    },
    dirty: () => !!g.take || ['counting', 'recording'].includes(g.phase),
    collect: () => {
      if (!g.take) throw new Error('Record a take before sending.');
      return {
        result: { take: 'take.wav', timing: g.take.timing },
        assets: {
          'take.wav': { blob: new Blob([g.take.bytes], { type: 'audio/wav' }), media_type: 'audio/wav' },
        },
      };
    },
    restore: async (draft) => {
      const item = draft.assets?.['take.wav'];
      if (!item?.blob) return;
      const bytes = new Uint8Array(await item.blob.arrayBuffer());
      if (g.take) URL.revokeObjectURL(g.take.url);
      g.take = {
        bytes,
        length: (bytes.length - 44) / 2,
        url: URL.createObjectURL(item.blob),
        timing: draft.result.timing,
      };
      g.phase = 'recorded';
      render();
      h.changed();
    },
    lock: (value) => {
      g.locked = value;
      if (value && g.take) {
        stopSources();
        release();
      }
      render();
    },
    freeze: () => {},
    dispose: () => {
      g.disposed = true;
      cancelAnimationFrame(g.animation);
      stopSources();
      release();
      if (g.take) URL.revokeObjectURL(g.take.url);
      if (g.guideUrl) URL.revokeObjectURL(g.guideUrl);
    },
  };
}

export function mountAudioReview(task, submission, root, h) {
  let playback = null,
    disposed = false;
  const urls = [];
  root.innerHTML = `<label class="field"><span>Dry take</span><audio controls preload="metadata"></audio></label><div class="alignment"><label for="offset-${h.esc(submission.id)}">Alignment · ms</label><input type="range" min="-2000" max="2000" step="1" value="0" aria-label="Alignment offset"><input id="offset-${h.esc(submission.id)}" type="number" min="-2000" max="2000" step="1" value="0"></div><p class="hint">Positive moves the take earlier. Listen to the complete take against the guide; device latency is not automatically corrected.</p><button class="button small" data-listen>▷ Listen together</button>`;
  const range = root.querySelector('[type=range]'),
    number = root.querySelector('[type=number]'),
    button = root.querySelector('[data-listen]');
  const operationId = submission.application?.operation_id;
  if (operationId) {
    button.disabled = true;
    (async () => {
      try {
        const operation = await (
          await h.api(`/api/v2/owner/operations/${encodeURIComponent(operationId)}`)
        ).json();
        if (disposed) return;
        const saved = (operation.options?.[submission.id] || operation.options)?.alignment_offset_ms ?? 0;
        range.value = saved;
        number.value = saved;
        button.disabled = false;
      } catch (e) {
        if (!disposed) h.error(`Saved alignment could not be loaded: ${e.message}`);
      }
    })();
  }
  const locked = submission.status !== 'pending';
  range.disabled = locked;
  number.disabled = locked;
  const offset = () => Math.max(-2000, Math.min(2000, Number(number.value) || 0));
  const stop = () => {
    if (!playback) return;
    for (const s of playback.sources) {
      try {
        s.stop();
      } catch {}
    }
    playback.ctx.close().catch(() => {});
    playback = null;
    button.textContent = '▷ Listen together';
  };
  const sync = (value) => {
    number.value = Math.max(-2000, Math.min(2000, Number(value) || 0));
    range.value = number.value;
    stop();
    h.changed();
  };
  range.oninput = () => sync(range.value);
  number.oninput = () => {
    range.value = offset();
    stop();
    h.changed();
  };
  number.onchange = () => sync(number.value);
  const take = asset(submission.assets, 'take.wav'),
    guide = asset(task.assets, 'guide.wav');
  (async () => {
    try {
      if (!take) throw new Error('The submission has no take.wav asset.');
      const blob = await (await h.api(take.url)).blob();
      if (disposed) return;
      const url = URL.createObjectURL(blob);
      urls.push(url);
      root.querySelector('audio').src = url;
    } catch (e) {
      h.error(e.message);
    }
  })();
  button.onclick = async () => {
    if (playback) {
      stop();
      return;
    }
    button.disabled = true;
    let ctx;
    try {
      if (!take || !guide) throw new Error('Guide or take asset is unavailable.');
      root.querySelector('audio').pause();
      ctx = new AudioContext();
      await ctx.resume();
      const buffers = await Promise.all(
        [guide, take].map(async (a) => ctx.decodeAudioData(await (await h.api(a.url)).arrayBuffer())),
      );
      if (disposed) {
        await ctx.close();
        return;
      }
      const sources = buffers.map((buffer, i) => {
        const s = ctx.createBufferSource(),
          gain = ctx.createGain();
        s.buffer = buffer;
        gain.gain.value = i === 0 ? 0.45 : 0.8;
        s.connect(gain).connect(ctx.destination);
        return s;
      });
      playback = { ctx, sources };
      const at = ctx.currentTime + 0.1,
        seconds = offset() / 1000;
      sources[0].start(at + Math.max(0, seconds));
      sources[1].start(at + Math.max(0, -seconds));
      let ended = 0;
      sources.forEach(
        (s) =>
          (s.onended = () => {
            if (++ended === 2 && playback?.ctx === ctx) stop();
          }),
      );
      button.textContent = '■ Stop listening';
    } catch (e) {
      ctx?.close().catch(() => {});
      h.error(e.message);
    } finally {
      button.disabled = false;
    }
  };
  return {
    options: () => ({ alignment_offset_ms: offset() }),
    dispose: () => {
      disposed = true;
      stop();
      urls.forEach((url) => URL.revokeObjectURL(url));
    },
  };
}

export function pcmWav(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2),
    view = new DataView(buffer),
    write = (o, s) => {
      for (let i = 0; i < s.length; i++) view.setUint8(o + i, s.charCodeAt(i));
    };
  write(0, 'RIFF');
  view.setUint32(4, 36 + samples.length * 2, true);
  write(8, 'WAVE');
  write(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  write(36, 'data');
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const value = Math.max(-1, Math.min(1, Number.isFinite(samples[i]) ? samples[i] : 0));
    view.setInt16(44 + i * 2, Math.round(value < 0 ? value * 32768 : value * 32767), true);
  }
  return new Uint8Array(buffer);
}
