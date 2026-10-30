# COAT

**Collab, anytime, anywhere.**

Give a small part of your work its own workspace, then bring the contribution
back to where it belongs.

**Experimental alpha.** Invite someone to rewrite a passage, check a few scene
attributes, or record a part over your guide track. Review their contribution
and export a new copy of your work.

The shared kernel is tested locally. Remote collaboration, real microphone
recording and native Audition playback still need verification. See
[the current evidence](docs/verification.md).

## Try it

Python 3.11+ is the only server dependency.

```sh
python3 -m coat serve
```

Open the **private owner URL** printed in the terminal. Create a text, fields,
or audio sample and open its invitation in another tab. Submit a contribution,
return to the owner workspace, prepare a preview, then accept that saved preview.
Unbound examples export files to `.coat/exports/`; bound tasks create source
copies alongside the original. Receipts show actual local output paths.

The owner URL grants administration access. Share only the invitation link.
A localhost link works only on the server computer. For another device, configure
an HTTPS reverse proxy/tunnel you control and use `--public-url https://...`.
Microphone access requires HTTPS outside localhost. COAT does not deploy a relay.

## Bind real work

For text, choose an explicit `[start,end)` range in Unicode code points. BOM
counts as one code point; CRLF counts as two. Only that range is shared.

```sh
python3 -m coat text invite --file /path/to/draft.md --start 40 --end 120 \
  --title 'Polish this passage' --instructions 'Keep the meaning.'
```

For structured data, invite individual existing scalar fields. Version 1
supports object-key JSON Pointers, not array edits or graph restructuring.

```sh
python3 -m coat fields invite --file /path/to/scene.json \
  --pointer /nodes/door/label --pointer /nodes/door/traversable \
  --title 'Check this doorway'
```

For Audition, save the session and export only the selected region as PCM WAV
at the session's sample rate. The `--start` value locates it on the timeline.

```sh
python3 -m coat audition invite --session /path/to/Song.sesx \
  --guide /path/to/chorus.wav --start 32 --bpm 120 --bars 4 \
  --title 'Four bars of harmony' --instructions 'One dry upper harmony.'
```

This adapter prepares a new session copy; it does not control a running Audition
window. Browser scheduling does not eliminate hardware latency. Listen and use
the preview's alignment adjustment. Native Audition opening/playback is a
separate verification step; see [Audition details](docs/audition.md).

## What the kernel guarantees

- Public context and assets are separate from private source bindings.
- Invitations expire and can be revoked; one task cannot read another's assets.
- Results are checked against a closed schema and adapter-specific constraints.
- Submissions and decisions are immutable. Exact retries do not duplicate work.
- Acceptance requires a saved preview, including its exact options and bytes.
- A changed source or altered staged output produces an explicit conflict.
- Outputs are new files; originals are never overwritten.
- Review decisions and delivery outcomes are separate. Interrupted publication
  can be inspected and recovered by matching sources and output digests.

One file is atomically published. A group of files is **not** a cross-filesystem
transaction: partial results are recorded and recovered explicitly. Adapters
are trusted local Python code. This is not a multi-tenant hosting service or a
sandbox for untrusted plugins. Whole-file source checks are conservative; there
is no automatic merging of concurrent edits.

## Architecture and extension

| Task | Shared workspace | Output |
| --- | --- | --- |
| `text.replace` | One selected passage | New text copy; unselected bytes preserved |
| `json.fields` | Invited scalar fields | New JSON copy; other values preserved |
| `audio.record` | Guide audio and browser recorder | New Audition SESX and recording |

All three use the same invitations, submissions, validation, saved previews,
decisions and recovery. Domain rules live in registered adapters. A fourth,
test-only adapter checks extension without changing the kernel.

```text
Human browser / agent client / local CLI
                  │
       Task → Submission → Preview → Decision → Receipt
                  │             │
          shared kernel     registered adapter
                  │             │
        durable publication ← exact proposed bytes
```

The kernel is in [`coat/kernel`](coat/kernel). The adapter protocol is in
[`coat/contracts.py`](coat/contracts.py), and explicit registration is in
[`coat/registry.py`](coat/registry.py). An adapter implements `prepare`,
`validate_result`, and `plan`; it computes bytes and source checks, while the
kernel owns publication. Browser editors are registered separately.

Read the [design and implementation plan](docs/kernel-design.md),
[protocol contract](CONTRACT.md), and [agent-client guide](docs/agent-client.md).
The current checkout includes Python, CLI and HTTP interfaces. It does not require an
LLM and does not yet include an MCP server or an agent planner.

## Verify the actual results

```sh
python3 -m unittest discover -s tests -v
node tests/recorder-worklet.test.cjs
python3 examples/evaluate.py
```

The evaluation runs the same HTTP lifecycle across three bound source files,
checks the actual output content and source preservation, and retains a report
with inspectable before/after artifacts under `.coat/evaluations/`. It uses
synthetic inputs, not real microphone performances or a user study.

Tests also exercise scope isolation, source conflicts, incorrect schemas,
concurrent processes/connections, retry identity, and recovery after partial
publication. See [verification evidence and remaining limits](docs/verification.md).

## Pre-release compatibility

This refactor introduces protocol v2 and `kernel.sqlite3`. The old alpha database
`coat.sqlite3` and its assets remain untouched. Old v1 invitations are not served
by v2, and no automatic migration/reapplication is performed. Create new
invitations for v2. Private state, recordings, and local source
checkpoints are excluded from Git through `.coat/`.

[Contributions](CONTRIBUTING.md) are welcome. Licensed under [MIT](LICENSE).
