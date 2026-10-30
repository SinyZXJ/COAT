"""Bounded PCM WAV validation and an explicitly synthetic demo guide."""

from __future__ import annotations

import base64
import binascii
import io
import math
import struct
import wave


MAX_AUDIO_BYTES = 24 * 1024 * 1024


class AudioError(ValueError):
    pass


def decode_wav(value: str, *, max_duration: float, max_bytes: int = MAX_AUDIO_BYTES):
    if not isinstance(value, str) or not value:
        raise AudioError("Provide a base64-encoded PCM WAV recording.")
    if len(value) > ((max_bytes + 2) // 3) * 4:
        raise AudioError("The decoded audio exceeds the size limit.")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise AudioError("The audio is not valid base64.") from exc
    return data, inspect_wav(data, max_duration=max_duration, max_bytes=max_bytes)


def inspect_wav(data: bytes, *, max_duration: float = 62, max_bytes: int = MAX_AUDIO_BYTES):
    if not isinstance(data, bytes) or len(data) < 44 or len(data) > max_bytes:
        raise AudioError("The WAV is empty or exceeds the decoded size limit.")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise AudioError("Only uncompressed RIFF PCM WAV is supported.")
    if struct.unpack_from("<I", data, 4)[0] + 8 != len(data):
        raise AudioError("The WAV container length is inconsistent.")
    # Validate chunks ourselves: wave.readframes alone tolerates truncated data.
    pos, fmt, pcm_size = 12, None, None
    while pos < len(data):
        if pos + 8 > len(data):
            raise AudioError("The WAV contains a truncated chunk header.")
        tag, size = struct.unpack_from("<4sI", data, pos)
        start, end = pos + 8, pos + 8 + size
        if end > len(data):
            raise AudioError("The WAV contains a truncated chunk.")
        if tag == b"fmt ":
            if fmt is not None or size < 16:
                raise AudioError("The WAV format chunk is invalid.")
            fmt = struct.unpack_from("<HHIIHH", data, start)
        if tag == b"data":
            if pcm_size is not None:
                raise AudioError("Multiple audio data chunks are not supported.")
            pcm_size = size
        pos = end + (size & 1)
    if pos != len(data) or fmt is None or pcm_size is None:
        raise AudioError("The WAV chunk layout is incomplete.")
    encoding, channels, rate, byte_rate, alignment, bits = fmt
    if encoding != 1 or channels not in (1, 2) or bits not in (8, 16, 24, 32):
        raise AudioError("Use PCM WAV with one or two channels and 8/16/24/32-bit samples.")
    if not 8000 <= rate <= 192000:
        raise AudioError("The WAV sample rate must be between 8 and 192 kHz.")
    expected_alignment = channels * bits // 8
    if alignment != expected_alignment or byte_rate != rate * alignment or pcm_size % alignment:
        raise AudioError("The WAV sample layout is inconsistent.")
    frames = pcm_size // alignment
    duration = frames / rate
    if frames == 0 or duration > max_duration + 1 / rate:
        raise AudioError(f"The recording must be nonempty and at most {max_duration:g} seconds.")
    try:
        with wave.open(io.BytesIO(data), "rb") as reader:
            if reader.getcomptype() != "NONE" or len(reader.readframes(frames)) != pcm_size:
                raise AudioError("The WAV audio data is incomplete.")
    except (wave.Error, EOFError) as exc:
        raise AudioError("The WAV cannot be decoded as PCM audio.") from exc
    return {
        "sample_rate": rate,
        "channels": channels,
        "sample_width": bits // 8,
        "frames": frames,
        "duration_seconds": duration,
        "size_bytes": len(data),
    }


def make_demo_wav(sample_rate: int = 48000) -> bytes:
    """Eight-second, four-bar synthetic guide; no third-party recordings."""
    duration, beat = 8.0, 0.5
    pcm = bytearray()
    roots = (261.63, 220.0, 174.61, 196.0)
    for index in range(int(duration * sample_rate)):
        t = index / sample_rate
        chord = roots[min(3, int(t / 2))]
        envelope = min(1.0, (t % 2) / 0.03) * min(1.0, (2 - t % 2) / 0.1)
        tone = sum(math.sin(2 * math.pi * chord * ratio * t) for ratio in (1, 1.25, 1.5)) * 0.055 * envelope
        phase = t % beat
        click = (
            0.22
            * math.sin(2 * math.pi * (1200 if int(t / beat) % 4 == 0 else 800) * phase)
            * math.exp(-phase * 70)
        )
        pcm.extend(struct.pack("<h", round(max(-1, min(1, tone + click)) * 32767)))
    out = io.BytesIO()
    with wave.open(out, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm)
    return out.getvalue()
