/* Capture is indexed to the same AudioContext frames that schedule the guide. */
class CoatRecorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.capture = null;
    this.blocks = 0;
    this.port.onmessage = ({ data }) => {
      if (data.type === 'arm') {
        if (
          !Number.isSafeInteger(data.startFrame) ||
          !Number.isSafeInteger(data.length) ||
          data.length <= 0 ||
          data.length > sampleRate * 62 ||
          data.startFrame <= currentFrame
        ) {
          this.port.postMessage({
            type: 'error',
            captureId: data.captureId,
            message: 'The recording clock could not be armed. Please try again.',
          });
          return;
        }
        this.capture = {
          captureId: data.captureId,
          start: data.startFrame,
          end: data.startFrame + data.length,
          samples: new Float32Array(data.length),
          written: 0,
          persisted: 0,
        };
        this.port.postMessage({ type: 'armed', captureId: data.captureId, startFrame: data.startFrame });
      } else if (data.type === 'cancel') this.capture = null;
    };
  }
  process(inputs, outputs) {
    const channels = inputs[0] || [];
    const frames = outputs[0]?.[0]?.length || 128;
    // The microphone is never monitored. Keep the graph active with silent output.
    for (const output of outputs) for (const channel of output) channel.fill(0);
    let energy = 0,
      peak = 0;
    if (channels.length) {
      const mic = channels[0];
      for (let i = 0; i < mic.length; i++) {
        energy += mic[i] * mic[i];
        peak = Math.max(peak, Math.abs(mic[i]));
      }
      if (++this.blocks % 6 === 0)
        this.port.postMessage({ type: 'meter', rms: Math.sqrt(energy / mic.length), peak });
    }
    const capture = this.capture;
    if (!capture || currentFrame + frames <= capture.start) return true;
    const first = Math.max(currentFrame, capture.start);
    const last = Math.min(currentFrame + frames, capture.end);
    if (last > first) {
      if (
        !channels.length ||
        channels.some((c) => c.length < last - currentFrame) ||
        first - capture.start !== capture.written
      ) {
        this.capture = null;
        this.port.postMessage({
          type: 'error',
          captureId: capture.captureId,
          message: 'Microphone input was interrupted. This take was discarded; please record again.',
        });
        return true;
      }
      for (let frame = first; frame < last; frame++) {
        let value = 0;
        for (const channel of channels) value += channel[frame - currentFrame];
        capture.samples[frame - capture.start] = value / channels.length;
      }
      capture.written += last - first;
    }
    if (capture.written - capture.persisted >= sampleRate || currentFrame + frames >= capture.end) {
      const part = capture.samples.slice(capture.persisted, capture.written);
      if (part.length)
        this.port.postMessage(
          { type: 'chunk', captureId: capture.captureId, offset: capture.persisted, samples: part },
          [part.buffer],
        );
      capture.persisted = capture.written;
    }
    if (currentFrame + frames >= capture.end) {
      this.capture = null;
      if (capture.written !== capture.samples.length) {
        this.port.postMessage({
          type: 'error',
          captureId: capture.captureId,
          message: 'The take is incomplete. Please record again.',
        });
      } else
        this.port.postMessage(
          {
            type: 'complete',
            captureId: capture.captureId,
            samples: capture.samples,
            startFrame: capture.start,
            length: capture.written,
          },
          [capture.samples.buffer],
        );
    }
    return true;
  }
}
registerProcessor('coat-recorder', CoatRecorder);
