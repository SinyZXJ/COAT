# Audition session-copy adapter

COAT adds an accepted recording to a **new saved `.sesx` file**. Open that
copy manually in Adobe Audition. It does not control a running Audition,
render its effects, read an unsaved time selection, or inject a live undo step.
The original project and its media are never written.

**Native Audition opening/playback has not been tested.** The development
machine is Linux and has no Audition installation. Passing XML tests is not
evidence that every supported Audition release will open the generated copy.

## First recording workflow

1. Save the source project in Audition. Export the desired accompaniment
   range as PCM WAV at the session sample rate, without changing its tempo.
   The guide's first sample must correspond to the task's `start_seconds`;
   count-in is added by COAT, not baked into the guide.
2. Create a local COAT task bound to that saved `.sesx`, its SHA-256, and the
   range's start in **seconds from session zero**, not a displayed SMPTE time.
3. Review the returned take against the guide. Positive alignment offset
   means the capture was late and needs to move earlier. Prepare a saved preview
   after choosing alignment; inspect its placement and output paths.
4. Accept that preview. The kernel creates a sibling `*.sesx` and a matching `*_Media/take.wav`.
   Open the copy in Audition and check the new `COAT take …` track.

If the saved source changes after task creation, COAT refuses the merge.
This check cannot see unsaved host changes. Save and create a fresh binding
instead of bypassing the conflict. A previous output is never overwritten.

## API and supported subset

The v2 workflow uses `AudioAdapter.plan` and the kernel's saved previews,
publication journal and recovery. `plan_take` is a pure helper: it returns
proposed session/media bytes and `status: prepared` without creating outputs.
The standalone `merge_take` helper below remains for format-level tooling; it
publishes immediately and is not the invitation/review API.

```python
from coat.adapters.audition import inspect_session, session_digest, merge_take

info = inspect_session("Song.sesx")
result = merge_take(
    "Song.sesx", "voice.wav", "Song_COAT.sesx",
    start_seconds=16.0,
    expected_sha256=info["base_sha256"],
    alignment_offset_ms=24,
    submission_id="take-01",
)
```

`inspect_session` returns `session_path`, `base_sha256`, `sample_rate`,
`duration_seconds`, `schema_version`, `audio_tracks`, and `host_verified: false`.
`merge_take` returns `output_path`, `media_path`, quantized `start_seconds`,
and `status: "session_copy_created"`. `AuditionError` and
`SessionConflictError` are `ValueError` subclasses; filesystem errors remain
`OSError` subclasses.

The alpha accepts UTF-8 SESX versions 1.1, 1.5, and 1.9 with a stereo session,
one stereo master last in track order, and the observed `session/tracks` plus
root `files` structure. Unknown schema versions, video tracks, surround/mono
sessions, invalid IDs, and broken file-ID references are rejected. Existing
audio/bus tracks, effects, automation, comments, CDATA, session state and
opaque metadata are retained in the XML DOM. Serialization may normalize XML
formatting. Only the copied session name/duration and master's display index
are updated, alongside the new track and media entry.

Recordings must be nonempty mono/stereo integer PCM WAV, 8/16/24/32-bit, at
the **same sample rate as the session**. The standalone format helper accepts
up to 64 MiB; v2 invitations have a combined decoded-asset limit of 24 MiB. The adapter does not
resample or convert floating-point WAV. A mono take gets a mono track, a
single `0 → 0` source-channel mapping, a centered track panner, and the empty
clip-panner component observed in native mono clips. A stereo take gets a
stereo track and `0 → 0, 1 → 1` mapping. Both route directly to the existing
master with unity gain, no added effects, and no inherited automation.
Existing solos, master effects and pan law still affect playback.

Timeline positions and source ranges are **samples**, not seconds. Placement
is `(start_seconds - alignment_offset_ms / 1000) * sample_rate`, rounded to
the nearest sample (half up). The complete original recording is retained;
an offset that would place it before zero is rejected instead of trimming.

The output must be a new file beside the source. This preserves resolution
of every existing relative media path, including Windows paths inspected on
Linux. Existing media paths are not rewritten or copied. The new WAV has both
absolute and relative references. Move the project together with all its
referenced media; the copied session is not a self-contained archive.

Publication uses a temporary file and an exclusive same-filesystem hard link,
so an existing output cannot be replaced even by a race. Filesystems without
hard-link support fail explicitly. Source SHA-256 is checked before preparation
and immediately before publication. There is no cross-process lock on Audition;
a save after the final check cannot be prevented, but never changes which
saved bytes COAT used or overwrites the source. In the v2 workflow, a crash can leave a partial media/session output. The
kernel records the operation before publishing and explicit recovery verifies
source and staged/output digests before completing it. The standalone helper
has no persistent journal and must not be used as a substitute for this flow.

## Format evidence and fixtures

Adobe describes SESX as small XML session files referencing separate audio:
[Create and open files](https://helpx.adobe.com/audition/desktop/importing-recording-and-playing/creating-opening-files.html).
The [official developer page](https://developer.adobe.com/audition/) advertises
SDKs for file formats, session conversion and control surfaces. This adapter
does not claim to use an official published schema or SDK. Adobe's
[multitrack documentation](https://helpx.adobe.com/ie/audition/using/basic-multitrack-controls.html)
describes mono/stereo tracks and the master as the last track.

Implementation was preceded by inspection of these fixed public sources:

- A real Audition 11.0 / SESX 1.5 [gdemsela session](https://github.com/TheSuperHackers/GeneralsGamePatch/blob/6c7f40d6af6a4babb77a33a4502ec7656446c13e/Patch104pZH/Design/Audio/gdemsela/gdemsela.sesx):
  track and clip fields, sample ranges, media references, effects, metadata,
  and a mono metronome track routed to the stereo master.
- The [AutomaticAudioSplicing base session](https://github.com/timi137137/AutomaticAudioSplicing/blob/b9ba35eddfe0f3acd145b752e9096bfa2a41ccf6/resources/base.sesx):
  an additional template reference (SESX 1.1, appVersion 22.0).
- A real Audition 13.0 / SESX 1.9 [click session](https://github.com/z-x/pushu.ps/blob/4c630f2e0bc5dd85769679b434b3569af34715c2/design/sound%2C%20click.sesx):
  current-family stereo track/clip representation.
- A real Audition 22.2 / SESX 1.9 [mono metronome session](https://github.com/Randomwaves/Synthgirl/blob/fe11457895060e78f3db4a16e75f33d9397e5d1f/02%20Software/Synthgirl-App-H723/Data/Metronome/Metronome.sesx):
  actual mono audio tracks with mono clips, including empty clipPan, a single
  source-channel mapping, and centered track StereoPanner.

`tests/fixtures/audition_stereo.sesx` is an independently written **synthetic
schema fixture**, not an Audition-saved project or native compatibility proof.
It includes artificial opaque effects/metadata to test preservation; its
placeholder guide media is not shipped. Public projects/media are not
redistributed as COAT fixtures. Local research copies and reports, when present,
live under ignored `.coat/research/` with their provenance and SHA-256.

## Verification and native acceptance

Run `python3 -m unittest discover -s tests -p test_audition.py -v`.
Tests cover sample placement, mono/stereo routing representation, source/media
preservation, CDATA and effect preservation, SHA conflicts including a save
before publication, output collisions, unsupported input and failed-write
cleanup. Real public sessions are also checked locally for preservation of
their existing track and metadata XML; these checks do not render audio.

The outstanding native acceptance check is to use a small saved project on
the user's Audition version, place mono speech and stereo test takes at a
nonzero position, open the copy without relinking, check both output channels
and the exact sample position, then save/reopen and compare existing clips,
FX, automation and routing. Until this is done, present the result as a
**prepared session copy**, never an already imported or host-verified take.
