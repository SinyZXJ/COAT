# Verification

The [20-format trial (中文)](research/format-trial.zh-CN.md) records the first
set of samples, including Excel recalculation and compilation of a returned TeX
document. The [six later file returns (中文)](research/file-returns.zh-CN.md)
cover PPTX, PDF, DOCX, IDML, JPEG and PNG.

## Release candidate checks

The Windows wheel for `1.0.0rc1` (SHA-256
`afb8a5bf7202be1e3cff5ae90a5ff3ac715b5652017b2d0816080b9f0ab22a98`)
passed the [fresh-environment install and upgrade check](../scripts/installed_check.py).
An open invitation and an accepted output survived the upgrade from `0.3.0a2`.
The probe also confirmed a deduplicated retry, recovery of an interrupted
publication, a changed-source conflict and the original file checksum.

On Windows, mpv `v0.41.0-dev-g41f6a6450` rendered the returned SRT and
WebVTT with the new first cue at 1.0 s, a clear frame at 2.5 s and the original
second cue at 3.5 s. The [player check](../scenarios/verify_player.py) compared
the rendered frames with the expected output.

## First-use browser regression

On 2026-11-29 both browser workflows passed on Windows with installed Chrome.
The Windows trial launcher also served the checked browser assets and returned
a reviewed file from a fresh temporary project. The Windows trial ZIP with
the separate subtitle translation field has SHA-256
`7acdc51c23758eb67f14bfa2b98280d128ad407e03d81f99db3e200beb1db8dd`.
This run used the development machine.

Run `python -m scenarios.first_use` with Playwright Chromium installed, or add
`--channel chrome` to use installed Chrome. The check uses two browser profiles
on one loopback host and a synthetic microphone. It creates a scoped invitation,
records, reloads the draft, attempts to send without a name, disconnects before
upload, and drops a successful submission response. It checks for exactly one
received contribution, then verifies the sample position in the returned SESX
and that the original bytes are intact. It also translates one cue in the public
SRT example and verifies every byte outside the chosen text.

Use `--screenshots PATH` for the desktop and 390-pixel browser states.
The [roadmap](roadmap.md) lists the current release criteria.

On Windows, run `python scripts/windows_trial.py` from a checkout with the
development dependencies installed. It creates `dist/COAT-Windows-first-use.zip`,
extracts the ZIP into a fresh directory and checks the packaged launcher's version.
It checks that the running launcher serves the Raincoat page, stylesheet and
three bundled fonts, then accepts a contribution and verifies the returned file.

## Assisted cross-network subtitle trial, 2026-11-29

A Windows owner shared one SRT cue with a phone through a temporary public
HTTPS guest endpoint. The first submission contained the English original in
the subtitle field and the Chinese translation in the optional note. After
guidance, a second submission on the original invitation carried the translation
in the cue. The owner accepted it. The returned SRT matched the original byte
for byte outside the first cue text, the original file digest matched, and the
public guest receipt reported delivery.

The updated form displays the source text above a separate, initially empty
translation field. A Chinese-locale browser check against the live invitation
verified their order at 390 pixels. The browser regression also checked
that entering a note alone cannot submit a translation and that a translated
draft survives a reload.

## Assisted Windows recording, 2026-11-29

A participant recorded 8 seconds of 48 kHz mono PCM using a real microphone
and Chrome on the host computer. Audition 2023 (23.0.0.54) opened the returned
SESX without relinking. The take occupied samples 96,000 through 479,999.
Both the guide and the microphone were present in both channels of Audition's
rendered mix. The operator saved a separate copy, closed it and reopened it
with both media references intact. The source file digest matched its original.

The participant initially believed an unnamed take had been submitted. The
operator found the retained draft, filled in the missing name and sent it.
The recording and reopening took place on the same Windows computer with
operator assistance.

## Network and package evaluation, 2026-10-30

The implementation has passed local automated checks and isolated multi-party
network simulations, followed by a real public Funnel round trip. Native Audition,
physical audio devices and independent users remain separate evidence categories.

### Results

| Check | Result |
| --- | --- |
| Kernel, adapters, HTTP, CLI, recovery and migration | 97 Python tests and 97 subtests pass |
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
| Real Tailscale Funnel | Public DNS, valid TLS 1.3, browser text/recording, offline queue, lost-response retry, resumed upload and file return pass |
| Native Audition and physical microphone | Not verified on this Linux development host |

Platform and executable evidence: [GitHub Actions run 41038273002](https://github.com/SinyZXJ/COAT/actions/runs/41038273002),
commit `f74bc0dfc801ffe4cc6ac4a0e79493021c3218af`.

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

## Public Funnel verification

The [public-network report](funnel-results.json) records a separate run through
Tailscale's actual internet entry. Participants ran in disposable Docker bridge
containers using public DNS (1.1.1.1 / 8.8.8.8), without Tailscale or the simulation
CA. Resolved addresses were public; HTTPX and Chromium validated the certificate,
and Chromium reported a secure context with TLS 1.3.

- Two browsers contributed different passages. One queued its submission offline;
  the other lost its first successful submission response. Both recovered, left
  exactly one contribution each, and combined into the expected file with outside
  bytes preserved.
- A browser recorded 12 seconds through WebAudio. A second client uploaded a
  1,152,044-byte WAV, closed its connection after 1 MiB and resumed the remainder.
  Both takes returned to one new SESX at the expected sample positions; existing
  tracks and the original session remained intact, and the resumed asset's digest
  matched the published WAV.
- The public entry returned 404 for owner routes and did not disclose the private
  source sentinel. Repeated acceptance left output modification times unchanged.

The first attempt reached the entry before Tailscale completed its initial ACME
certificate provisioning and failed its TLS handshake. After the certificate
was issued, the complete workflow passed with certificate validation enabled.
Local Linux operator permission was also required. COAT now retains this specific
setup requirement after the Tailscale process exits instead of replacing it with
a generic disconnection message.

The test invitations and COAT-owned tunnel were closed afterward. This establishes
use of the real public transport, but the containers still ran on one physical
host and recording used a synthetic microphone. It is not a geographic latency
study, physical-device test or native Audition playback check.

To repeat, start a host with a synthetic workspace and enable its remote entry;
then run the following in another terminal:

```sh
docker build -t coat-scenarios:local -f scenarios/Dockerfile .
python -m scenarios.funnel --state /path/to/the/hosts/data-directory
```

The script creates its own fixture folder under the host's open workspace,
revokes its test tasks afterward, and saves reports/screenshots in `.coat/funnel/`.
Stop sharing in COAT when finished.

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
