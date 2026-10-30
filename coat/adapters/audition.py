"""Offline Audition SESX copy adapter; see docs/audition.md for evidence/limits."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import io
import os
from pathlib import Path
import re
import tempfile
import uuid
import wave
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError

SUPPORTED_VERSIONS = frozenset({"1.1", "1.5", "1.9"})
MAX_SESSION_BYTES = 32 * 1024 * 1024
MAX_WAV_BYTES = 64 * 1024 * 1024


class AuditionError(ValueError):
    """The input cannot be copied safely by this adapter."""


class SessionConflictError(AuditionError):
    """The saved source session differs from the task's base snapshot."""


def _read_limited(path: Path, limit: int) -> bytes:
    with path.open("rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise AuditionError(f"File exceeds adapter size limit: {path.name}")
    return data


def session_digest(path: str | Path) -> str:
    """SHA-256 of the exact saved source bytes, including XML whitespace."""
    return hashlib.sha256(_read_limited(Path(path), MAX_SESSION_BYTES)).hexdigest()


def _children(node, tag=None):
    return [
        child
        for child in node.childNodes
        if child.nodeType == Node.ELEMENT_NODE and (tag is None or child.tagName == tag)
    ]


def _one(node, tag):
    matches = _children(node, tag)
    if len(matches) != 1:
        raise AuditionError(f"Unsupported SESX: expected one {tag} element")
    return matches[0]


def _int_attr(node, key, minimum=0):
    value = node.getAttribute(key)
    if not re.fullmatch(r"[0-9]+", value):
        raise AuditionError(f"Unsupported SESX: invalid {node.tagName}.{key}")
    number = int(value)
    if number < minimum or number > 2**53 - 1:
        raise AuditionError(f"Unsupported SESX: out-of-range {key}")
    return number


def _parse(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AuditionError("Only UTF-8 SESX sessions are supported") from exc
    # Keep the ordinary empty SESX doctype; never expand entities/external DTDs.
    if re.search(r"<!ENTITY", text, re.I):
        raise AuditionError("SESX entity declarations are not supported")
    doctypes = re.findall(r"<!DOCTYPE[^>]*>", text, re.I)
    if len(doctypes) > 1 or any(not re.fullmatch(r"<!DOCTYPE\s+sesx\s*>", d) for d in doctypes):
        raise AuditionError("Only the empty SESX document type is supported")
    try:
        document = minidom.parseString(data)
    except (ExpatError, ValueError) as exc:
        raise AuditionError("Invalid SESX XML") from exc
    root = document.documentElement
    if root.tagName != "sesx" or root.namespaceURI or root.getAttribute("version") not in SUPPORTED_VERSIONS:
        raise AuditionError("Unsupported SESX schema version (supported: 1.1, 1.5, 1.9)")
    session = _one(root, "session")
    if session.getAttribute("audioChannelType") != "stereo":
        raise AuditionError("Only stereo Audition sessions are supported")
    rate = _int_attr(session, "sampleRate", 1)
    if not 8000 <= rate <= 384000:
        raise AuditionError("Unsupported session sample rate")
    _int_attr(session, "duration")
    tracks, files = _one(session, "tracks"), _one(root, "files")
    master = _one(tracks, "masterTrack")
    if _one(master, "trackAudioParameters").getAttribute("audioChannelType") != "stereo":
        raise AuditionError("Only stereo master tracks are supported")
    children = _children(tracks)
    if any(t.tagName not in {"audioTrack", "busTrack", "masterTrack"} for t in children):
        raise AuditionError("Unsupported track structure")
    ids = [_int_attr(t, "id") for t in children]
    indexes = [_int_attr(t, "index") for t in children]
    if len(ids) != len(set(ids)) or len(indexes) != len(set(indexes)):
        raise AuditionError("Duplicate track ID or index")
    if _int_attr(master, "index") != max(indexes) or children[-1] is not master:
        raise AuditionError("Expected the master track last in this SESX structure")
    file_nodes = _children(files)
    if any(f.tagName != "file" for f in file_nodes):
        raise AuditionError("Unsupported file table")
    file_ids = [_int_attr(f, "id") for f in file_nodes]
    if len(file_ids) != len(set(file_ids)):
        raise AuditionError("Duplicate media file ID")
    for clip in tracks.getElementsByTagName("audioClip"):
        if _int_attr(clip, "fileID") not in file_ids:
            raise AuditionError("An existing clip references an unknown media file")
        for key in ("id", "startPoint", "endPoint", "sourceInPoint", "sourceOutPoint"):
            _int_attr(clip, key)
    return document, session, tracks, files, master, rate


def inspect_session(path: str | Path) -> dict:
    """Inspect supported saved structure; does not verify native opening."""
    source = Path(path).expanduser().resolve(strict=True)
    if source.suffix.lower() != ".sesx":
        raise AuditionError("The source must be a saved .sesx session")
    data = _read_limited(source, MAX_SESSION_BYTES)
    document, session, tracks, _, _, rate = _parse(data)
    return {
        "session_path": str(source),
        "base_sha256": hashlib.sha256(data).hexdigest(),
        "sample_rate": rate,
        "duration_seconds": _int_attr(session, "duration") / rate,
        "schema_version": document.documentElement.getAttribute("version"),
        "audio_tracks": len(_children(tracks, "audioTrack")),
        "host_verified": False,
    }


def _decimal(value, name):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise AuditionError(f"{name} must be a finite number") from exc
    if not number.is_finite():
        raise AuditionError(f"{name} must be a finite number")
    if number.copy_abs() > 2**53 - 1:
        raise AuditionError(f"{name} is out of range")
    return number


def _node(document, tag, attrs=None, text=None):
    node = document.createElement(tag)
    for key, value in (attrs or {}).items():
        node.setAttribute(key, str(value))
    if text is not None:
        node.appendChild(document.createTextNode(text))
    return node


def _component(document, prefix, kind, params):
    names = {
        "Fader": ("Gain" if prefix == "clip" else "Fader", "volume"),
        "Mute": ("Mute", "Mute"),
        "StereoPanner": ("Pan", "StereoPanner"),
    }
    suffix, name = names[kind]
    component = _node(
        document,
        "component",
        {
            "componentGuid": str(uuid.uuid4()),
            "componentID": f"Audition.{kind}",
            "id": prefix + suffix,
            "name": name,
            "powered": "true",
        },
    )
    for index, parameter_name, value in params:
        attrs = {"index": index, "parameterValue": value}
        if parameter_name:
            attrs["name"] = parameter_name
        component.appendChild(_node(document, "parameter", attrs))
    return component


def _neutral_components(document, parent, prefix, channels=2):
    parent.appendChild(_component(document, prefix, "Fader", [(0, "volume", 1), (1, "static gain", 1)]))
    parent.appendChild(_component(document, prefix, "Mute", [(0, "", 0), (1, "mute", 0)]))
    if prefix == "clip" and channels == 1:
        # Observed in a native 22.2 mono clip: panning belongs to its track.
        parent.appendChild(_node(document, "component", {"id": "clipPan", "powered": "true"}))
    else:
        parent.appendChild(_component(document, prefix, "StereoPanner", [(0, "Pan", 0)]))


def _new_track(document, track_id, index, master_id, file_id, clip_id, start, frames, channels, name):
    track = _node(
        document,
        "audioTrack",
        {
            "automationLaneOpenState": "false",
            "id": track_id,
            "index": index,
            "select": "false",
            "visible": "true",
        },
    )
    params = _node(
        document, "trackParameters", {"trackHeight": 134, "trackHue": -1, "trackMinimized": "false"}
    )
    params.appendChild(_node(document, "name", text=name))
    track.appendChild(params)
    audio = _node(
        document,
        "trackAudioParameters",
        {
            "audioChannelType": "mono" if channels == 1 else "stereo",
            "automationMode": 1,
            "monitoring": "false",
            "recordArmed": "false",
            "solo": "false",
            "soloSafe": "false",
        },
    )
    audio.appendChild(_node(document, "trackOutput", {"outputID": master_id, "type": "trackID"}))
    audio.appendChild(_node(document, "trackInput", {"inputID": -1}))
    _neutral_components(document, audio, "track")
    track.appendChild(audio)
    clip = _node(
        document,
        "audioClip",
        {
            "clipAutoCrossfade": "true",
            "crossFadeHeadClipID": -1,
            "crossFadeTailClipID": -1,
            "endPoint": start + frames,
            "fileID": file_id,
            "hue": -1,
            "id": clip_id,
            "lockedInTime": "false",
            "looped": "false",
            "name": name,
            "offline": "false",
            "select": "false",
            "sourceInPoint": 0,
            "sourceOutPoint": frames,
            "startPoint": start,
            "zOrder": 0,
        },
    )
    _neutral_components(document, clip, "clip", channels)
    for tag, point in (("fadeIn", 0), ("fadeOut", frames)):
        clip.appendChild(
            _node(
                document,
                tag,
                {
                    "crossFadeLinkType": "linkedAsymmetric",
                    "endPoint": point,
                    "shape": 19,
                    "startPoint": point,
                    "type": "log",
                },
            )
        )
    mapping = _node(document, "channelMap")
    for channel_index in range(channels):
        mapping.appendChild(
            _node(document, "channel", {"index": channel_index, "sourceIndex": channel_index})
        )
    clip.appendChild(mapping)
    track.appendChild(clip)
    return track


def _publish_new(path, data):
    """Publish atomically without overwrite, using a same-filesystem hard link.

    Fail on filesystems without hard links rather than use an overwriting rename.
    """
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".coat-", dir=path.parent, delete=False) as handle:
            temp_path = Path(handle.name)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp_path, path)
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def _append_take(
    document,
    session,
    tracks,
    files,
    master,
    rate,
    raw_wav,
    output,
    start_seconds,
    alignment_offset_ms,
    submission_id,
    media_name,
):
    if not isinstance(raw_wav, bytes) or len(raw_wav) > MAX_WAV_BYTES:
        raise AuditionError("Recording exceeds the PCM WAV limit")
    try:
        with wave.open(io.BytesIO(raw_wav), "rb") as handle:
            channels, width, wav_rate, frames, compression, _ = handle.getparams()
            if compression != "NONE" or channels not in {1, 2} or width not in {1, 2, 3, 4} or not frames:
                raise AuditionError("Recording must be a nonempty mono/stereo PCM WAV")
            if wav_rate != rate:
                raise AuditionError(
                    f"Recording sample rate {wav_rate} does not match session {rate}; resample explicitly first"
                )
            if len(handle.readframes(frames)) != frames * channels * width:
                raise AuditionError("Recording WAV data is truncated")
    except (wave.Error, EOFError) as exc:
        raise AuditionError("Recording must be an uncompressed PCM WAV") from exc
    start = _decimal(start_seconds, "start_seconds")
    offset = _decimal(alignment_offset_ms, "alignment_offset_ms") / 1000
    if start < 0 or start - offset < 0:
        raise AuditionError("Alignment places recording before zero; adjust the offset or task start")
    position = int(((start - offset) * rate).to_integral_value(rounding=ROUND_HALF_UP))
    if position + frames > 2**53 - 1:
        raise AuditionError("Recording position is out of range")
    label = "COAT take" + (" " + str(submission_id)[:80] if submission_id else "")
    if any(ord(c) < 32 and c not in "\t\n\r" for c in label):
        raise AuditionError("Submission ID contains unsupported control characters")
    # The metronome track lives outside <tracks>, but also owns a track ID.
    all_tracks = [
        node
        for node in session.getElementsByTagName("*")
        if node.tagName.endswith("Track") and node.hasAttribute("id")
    ]
    track_id = max(_int_attr(t, "id") for t in all_tracks) + 1
    index = _int_attr(master, "index")
    file_id = max((_int_attr(f, "id") for f in _children(files)), default=-1) + 1
    clip_id = max((_int_attr(c, "id") for c in tracks.getElementsByTagName("audioClip")), default=-1) + 1
    new_track = _new_track(
        document,
        track_id,
        index,
        _int_attr(master, "id"),
        file_id,
        clip_id,
        position,
        frames,
        channels,
        label,
    )
    tracks.insertBefore(new_track, master)
    master.setAttribute("index", str(index + 1))
    session.setAttribute("duration", str(max(_int_attr(session, "duration"), position + frames)))
    names = _children(session, "name")
    if names:
        for child in list(names[0].childNodes):
            names[0].removeChild(child)
        names[0].appendChild(document.createTextNode(output.name))
    media_dir = output.parent / (output.stem + "_Media")
    media_path = media_dir / media_name
    files.appendChild(
        _node(
            document,
            "file",
            {
                "absolutePath": str(media_path),
                "id": file_id,
                "mediaHandler": "AmioWav",
                "relativePath": media_path.relative_to(output.parent).as_posix(),
            },
        )
    )
    return position / rate, media_path


def plan_take(
    session_path,
    raw_wav,
    output_path,
    start_seconds,
    expected_sha256,
    alignment_offset_ms=0,
    submission_id="",
) -> dict:
    """Compute a sibling SESX and media bytes without publishing any files.

    A resulting negative position is rejected, never silently clamped or trimmed.
    """
    source = Path(session_path).expanduser().resolve(strict=True)
    output = Path(output_path).expanduser().absolute()
    if source.suffix.lower() != ".sesx" or output.suffix.lower() != ".sesx":
        raise AuditionError("Source and output must have .sesx extensions")
    if output.parent.resolve(strict=True) != source.parent or output.resolve() == source:
        raise AuditionError("Output must be a new .sesx file beside the source session")
    if output.exists() or output.is_symlink():
        raise AuditionError("Output already exists; it will not be overwritten")
    if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
        raise AuditionError("A valid base SHA-256 is required")
    expected_sha256 = expected_sha256.lower()
    data = _read_limited(source, MAX_SESSION_BYTES)
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise SessionConflictError("Source session changed since task creation; rebind the saved session")
    document, session, tracks, files, master, rate = _parse(data)
    position, media_path = _append_take(
        document,
        session,
        tracks,
        files,
        master,
        rate,
        raw_wav,
        output,
        start_seconds,
        alignment_offset_ms,
        submission_id,
        "take.wav",
    )
    result_bytes = document.toxml(encoding="UTF-8")
    # A sibling copy retains exactly the same relative-media resolution base,
    # including sessions with Windows paths being prepared on another OS.
    if session_digest(source) != expected_sha256:
        raise SessionConflictError("Source session changed during preparation")
    return {
        "output_path": str(output),
        "start_seconds": position,
        "media_path": str(media_path),
        "status": "prepared",
        "session_bytes": result_bytes,
        "media_bytes": raw_wav,
    }


def merge_take(
    session_path,
    wav_path,
    output_path,
    start_seconds,
    expected_sha256,
    alignment_offset_ms=0,
    submission_id="",
) -> dict:
    """Standalone compatibility helper; the v2 kernel uses only pure plan_take."""
    source = Path(session_path).expanduser().resolve(strict=True)
    raw_wav = _read_limited(Path(wav_path), MAX_WAV_BYTES)
    plan = plan_take(
        source, raw_wav, output_path, start_seconds, expected_sha256, alignment_offset_ms, submission_id
    )
    media_path, output = Path(plan["media_path"]), Path(plan["output_path"])
    media_dir = media_path.parent
    media_created = False
    published = False
    try:
        media_dir.mkdir()
        media_created = True
        _publish_new(media_path, raw_wav)
        if session_digest(source) != expected_sha256:
            raise SessionConflictError("Source session changed before publication")
        _publish_new(output, plan["session_bytes"])
        published = True
    finally:
        if media_created and not published:
            media_path.unlink(missing_ok=True)
            media_dir.rmdir()
    return {
        **{key: plan[key] for key in ("output_path", "start_seconds", "media_path")},
        "status": "session_copy_created",
    }


def plan_takes(session_path, selections, output, expected_sha256):
    source = Path(session_path).resolve(strict=True)
    data = _read_limited(source, MAX_SESSION_BYTES)
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise SessionConflictError("Source session changed since task creation")
    document, session, tracks, files, master, rate = _parse(data)
    media, positions = [], []
    for item in selections:
        position, path = _append_take(
            document,
            session,
            tracks,
            files,
            master,
            rate,
            item.assets["take.wav"].data,
            output,
            item.binding["start_seconds"],
            item.options.get("alignment_offset_ms", 0),
            item.contributor,
            "take-" + item.submission_id + ".wav",
        )
        media.append((path, item.assets["take.wav"].content))
        positions.append({"contributor": item.contributor, "start_seconds": position})
    if session_digest(source) != expected_sha256:
        raise SessionConflictError("Source session changed during preparation")
    return document.toxml(encoding="UTF-8"), media, positions
