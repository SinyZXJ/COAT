# Kernel v2 verification — 2026-10-27 (Asia/Singapore)

## Automated evidence

| Layer | Evidence |
| --- | --- |
| Python kernel, schemas, adapters, HTTP, CLI | 81 unittest cases pass |
| AudioWorklet PCM processor | 5 Node tests pass |
| Three bound domains | `examples/evaluate.py` completes all three through real local HTTP and retains inspectable outputs |
| Extension | A fourth, test-only two-file adapter registers without modifying the kernel |
| Privacy and scope | Private sentinel text absent from guest responses; text preserves unselected bytes; JSON changes only invited pointers |
| Retry and concurrency | Identical retries preserve IDs/files; changed payload conflicts; independent SQLite connections serialize acceptance, quotas and revocation |
| Preview integrity | Source changes, foreign previews, unknown fields/schemas/adapters, and altered staged content fail explicitly |
| Interrupted application | Partial output recovery only writes missing files; conflicting output is not overwritten |
| Actual process exit | A subprocess exits via `os._exit(23)` after file publication and before receipt commit; reopening sees applying, recovery verifies bytes, and file mtime stays unchanged |
| Conservative recovery | Changed source still produces conflict during recovery, even if output files exist |

The retained evaluation report from this run is under
`.coat/evaluations/20261026T173629.464590Z/`. The folder includes original files,
new output files, `report.json`, and a readable `report.md`. It verifies:

- A selected Chinese paragraph is replaced while BOM/newline/outside-byte cases
  are separately covered by tests. Private surrounding content is withheld.
- Two scene graph fields change; positions, other nodes, edges and private
  metadata remain semantically intact.
- A synthetic PCM recording produces a new SESX clip at **15.875 seconds**
  (16 seconds minus a 125 ms review offset), preserving the raw PCM and source.

The evaluation is a deterministic integration run. Its timings are local
observations, not comparative performance benchmarks or evidence of usability.

## Browser verification

Verified in the Codex in-app Chromium browser at local port 8877:

- Created a Chinese text task through the owner form, opened its guest link,
  edited and submitted the passage, prepared a server preview, and accepted it.
  The generated `result.txt` was read back and matched the submitted text.
- Created a scene-field example, changed both a string and a boolean in the
  guest editor, submitted, previewed and accepted it. The actual `result.json`
  contained exactly the two submitted values.
- Created an audio example, checked the guest guide/microphone entry UI, and
  submitted an explicitly synthetic PCM fixture programmatically. In the owner
  UI, previewed at +125 ms, changed to +150 ms and verified that the old preview
  disappeared and acceptance became disabled, then prepared/accepted +125 ms.
  The final receipt was applied and alignment was locked to the saved value.
- Fixed an observed UI bug during this check: editing the numeric alignment now
  invalidates a preview on input, rather than waiting for the field to lose focus.
- Syntax checks passed for `app.js`, `audio-workspace.js` and the processor.

The screenshot is retained at `.coat/browser-v2/text-roundtrip.jpg`. Local demo
state and browser-generated files are in `.coat/browser-v2/`. These checks use
automated browser actions with labeled fixtures; they are not an independent
human-user study or real microphone verification.

## Reproduce

```sh
python3 -m unittest discover -s tests -v
node tests/recorder-worklet.test.cjs
python3 examples/evaluate.py
```

The Python runtime has no external dependency. HTTP tests need local loopback
network access. Node is only needed for frontend/processor developer checks.
Test and evaluation temporary artifacts live under ignored COAT `.coat/` storage.

## Limits that remain

- Real microphone capture, device latency, drift, clipping and browser processing.
- Native Adobe Audition opening/playback, especially mono routing and third-party
  effect preservation. XML correctness is not a substitute for this check.
- Remote two-device HTTPS collaboration and phone/Bluetooth recording quality.
- Independent human collaborators completing tasks without developer coaching.
- Automatic extraction of a selection from arbitrary applications.

File delivery creates new copies. Whole-file source hashes reject any saved
source change; there is no automatic rebasing. Multiple accepted contributions
from one base create independent copies, not cumulative edits. Publication is
atomic per file, not atomic across multiple files. Filesystems without hard-link
support fail explicitly. Trusted adapters and the local filesystem are part of
the host trust boundary; this is not an untrusted-plugin sandbox.

## Receipt meaning

`accepted` is an owner's decision. `application.status` independently reports
`applying`, `applied`, `conflict`, or `failed`. An interrupted `applying` operation
requires explicit recovery. `applied` means the planned output files were
published and verified; it does not mean a native application has opened them.
