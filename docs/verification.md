# Verification — 2026-10-30

The implementation has passed local automated checks and isolated multi-party
network simulations. Public Funnel, native Audition, physical audio devices and
independent users are separate evidence categories.

## Results

| Check | Result |
| --- | --- |
| Kernel, adapters, HTTP, CLI, recovery and migration | 94 Python tests and 97 subtests pass |
| AudioWorklet clock, capture and PCM behavior | 5 Node tests pass |
| Browser positions → exact source selection | 3 Node tests pass, covering CRLF, emoji and BOM |
| Ten complete collaboration scenarios × four conditions × three repetitions | **120 / 120 pass** |
| LAN HTTP browser, separate participant container | Complete contribution and file return pass |
| Multi-chunk recording | Resumed a 1,152,044-byte WAV from offset 1,048,576; returned bytes match SHA-256 |
| Incomplete browser drafts | Empty numeric field and unlabeled annotation survive reload; completed results submit |
| Rendered source selection | CRLF and emoji selection creates exactly the intended shared passage |
| Desktop and 390-pixel browser viewport | Reviewed rendered states; no horizontal overflow in the checked mobile editor |
| Installed wheel in a clean virtual environment | Real server, browser assets, remote submission, saved review and returned file pass; public owner routes return 404 |
| SQLite schema v2 → v3 | Backup created; old invitation and accepted receipt retained without reapplication |
| Code checks | Ruff and Prettier pass |
| Ubuntu, macOS and Windows CI, Python 3.11 / 3.13 | All six platform/package checks pass, including clean installed workflows |
| GitHub CI collaboration run | 40 / 40 scenario/condition pairs pass, followed by LAN, resumed upload and rendered UI checks |
| Windows standalone executable | Starts the server and completes remote contribution, review and file return in CI |
| Real Tailscale Funnel | Local service reached; account requires first-time Funnel enablement. Public round trip pending |
| Native Audition and physical microphone | Not verified on this Linux development host |

Platform and executable evidence: [GitHub Actions run 41017284025](https://github.com/SinyZXJ/COAT/actions/runs/41017284025),
commit `63243b858629f079c41e906c348b9b0298e464f5`.

The machine-readable aggregate is [scenario-results.json](scenario-results.json).
Detailed local outputs and screenshots are retained under `.coat/simulation/`;
credentials, databases and test TLS private keys are excluded from Git and CI artifacts.

## Ten workflows

| Scenario | Participants | Independently checked result |
| --- | --- | --- |
| Remote vocal | Owner + one browser | Correct WAV length/rate and SESX sample position |
| Ensemble recording | Owner + three browsers | Three takes in one session, distinct media and preserved existing tracks |
| Shared article | Owner + two browsers | Chinese/emoji/CRLF passages combined; outside bytes unchanged |
| Scoped code repair | Owner + one browser | Invited function repaired; trusted fixture computes its expected answer |
| Localization | Owner + three browsers | Three scalar translations combined; other JSON values intact |
| Scene graph review | Owner + two browsers | Label and passability updated; geometry and edges preserved |
| Experiment data review | Owner + two browsers | Numeric CSV cells changed; other cells intact |
| Subtitle translation | Owner + two browsers | Selected cue texts changed; timing and private cue bytes preserved |
| Design review | Owner + two browsers | Image unchanged; sidecar contains bounded, attributed regions |
| Human and agent configuration review | Owner + browser + programmatic client | Both contributions use the same protocol and combined decision |

Each workflow runs under:

- **Normal:** isolated owner/guest networks joined by an HTTPS proxy.
- **Slow:** 125 ms delay on each proxy direction and 125,000 bytes/s upload pacing.
- **Disconnect:** first upload chunk connection dropped; first submission response
  lost after the server commits it. Retrying must leave one contribution.
- **Restart:** owner process exits after publishing its first result file and
  before committing the receipt. The controller restarts the container; startup
  recovers the saved plan, and repeated acceptance preserves file modification times.

All participants use separate containers and browser profiles. They share neither
the owner's filesystem nor its database. Chromium validates a test certificate
whose CA is installed only inside those containers. Browser recording uses a
synthetic microphone source and the real WebAudio/AudioWorklet code.

This is network/process isolation on **one physical Linux host**. It does not
establish geographic internet performance, physical microphone quality, native
Audition playback, support for every mobile browser, or independent human usability.
The programmatic agent in scenario 10 is deterministic; it does not evaluate an LLM.

## Fixes and optimization from the evaluation

The initial run exposed a browser persistence race: an earlier “saved” status
could remain visible before the newest edit committed. Saving now snapshots raw
editor state, queues writes and acknowledges only the latest committed version.
The complete 120-run matrix passed after the fix.

Cross-platform checks also exposed Windows SQLite-handle cleanup in the test
harness and line-ending assumptions in a fixture. Both were corrected. Browser
textarea normalization required a product fix: selection positions now map back
to the original source code points, preserving CRLF and emoji boundaries. A real
browser selection and three focused Node checks cover that behavior.

The host task-list response omits full private source snapshots. Binary assets
use resumable chunks and file-backed staging/publication rather than whole-file
base64 request bodies. Closed invitation upload staging is reclaimed at startup.
The owner list scrolls independently when many tasks accumulate. Recording states
were simplified, repeated guidance removed, and microphone resources released
when a completed take is submitted. A focused eight-run recording check covers
both music scenarios under the four conditions after that UI/resource refinement.

Observed median scenario durations in this environment were 2.83 s normal,
5.38 s slow, 8.09 s disconnect and 4.27 s restart. They include automation and
container overhead, and are reproducibility observations rather than product
latency promises or comparisons with other tools.

## Reproduce

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
node tests/recorder-worklet.test.cjs
node tests/selection.test.cjs
python -m build
python scripts/installed_check.py
python scripts/simulation_setup.py
docker compose -p coat-evaluation -f scenarios/compose.yaml up --build -d
python -m scenarios.run --repetitions 3
python -m scenarios.probes
docker compose -p coat-evaluation -f scenarios/compose.yaml exec -T -u 0 owner python -m scenarios.ui
docker compose -p coat-evaluation -f scenarios/compose.yaml down
```

On Linux, set `COAT_UID` and `COAT_GID` to your UID/GID if they differ from 1000.
The scenario controller needs Docker and OpenSSL. CI runs one repetition of all
40 scenario/condition pairs plus the LAN, upload and UI checks.

## Meaning of a successful return

`accepted` records an owner's decision. `application.status` separately reports
`applying`, `applied`, `conflict` or `failed`. `applied` means the reviewed output
files were published and their digests checked. It does not assert that another
application has opened or rendered them. Multiple-file publication is recoverable,
not atomic as one group; hard-link-capable local filesystems are required.
