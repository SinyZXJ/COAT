# Collaboration kernel

COAT gives a bounded contribution a workspace and a reviewed route back to its
source. Its implementation is executable protocol and state-management code;
Markdown documents the contract and does not enforce it.

## Boundaries

| Layer | Responsibility |
| --- | --- |
| `kernel/` | Invitations, immutable submissions, binary staging, validation, saved plans, decisions, journal and receipts |
| `adapters/` | Select shared context, validate domain semantics, compose compatible changes and calculate output bytes |
| `server.py`, `cli.py`, `client.py` | Local owner, remote contributor and programmatic access |
| `connections/` | Lifecycle of the foreground Tailscale tunnel; LAN and existing HTTPS origins |
| `web/` | Source selection, bounded editors, local drafts, review and delivery feedback |
| `scenarios/` | Isolated participants, network faults and independent output inspection |

Domain names are registered in `registry.py`; the kernel does not dispatch on
text, music or scene graphs. Trusted Python adapters return `PreparedChange`
objects. They do not publish destination files. New task types can use the JSON
editor fallback, with a dedicated browser editor added separately.

## Data model

- **Task:** public context, result schema, adapter version and shared assets.
  A separate private binding records source path, base digest and selected scope.
- **Invitation:** an independently revocable bearer capability for one task.
  It exposes neither other contributors' results nor local source paths.
- **Submission:** immutable typed result, owned asset copies, contributor and
  idempotency key. A key identifies one payload and invitation within a task.
- **Operation:** one saved plan for one or more submissions, including exact
  options, member digests, source checks, staged outputs and hashes.
- **Receipt:** the decision and the actual file-delivery outcome, kept separately.

SQLite transactions serialize state changes across threads and processes. WAL
allows readers while writes commit. Files carry SHA-256 integrity metadata;
asset names never become contributor-chosen filesystem paths.

## Composition and publication

`prepare → contribute → compose → accept → publish` is the common lifecycle.
`compose` is optional for an adapter. The six built-in adapters require one
source and base version for a combined result. Text ranges, JSON pointers, CSV
cells and subtitle cues must be disjoint. Recording takes and image annotations
may accumulate. Contributions of different adapter types are separate operations.

The owner previews a specific selection and options. The kernel stages the
calculated bytes, then persists the plan and all member identities. Accepting
that ID decides all members in one SQLite transaction. It never re-runs adapter
planning. Source versions, submitted assets and staged content are checked before
publication; a stale plan produces a conflict.

Each output is written to a temporary file beside its destination, fsynced, then
published with an exclusive hard link. Existing paths are not overwritten. A
multi-file operation can be interrupted between outputs: its journal precedes
the writes, and recovery verifies existing outputs before completing missing ones.
Recovery does not regenerate the plan. Startup resumes interrupted `applying`
operations; `conflict` and `failed` remain visible for explicit owner action.

A receipt marked `applied` means the planned files were published. It does not
mean Audition or another native application has opened them. Source changes are
checked conservatively at whole-file granularity. The source app is not locked;
its unsaved changes cannot be observed. COAT never overwrites its source.

## Remote and local work

The owner API binds to localhost. A separate guest application serves scoped
invitations and has no owner routes, even if presented with the owner token.
Tailscale Funnel exposes only that guest application over HTTPS. Collaborators
need no Tailscale installation. The host owns a foreground tunnel process and
terminates only that process on stop; existing Tailscale listeners are preserved.

LAN mode serves the same guest contract directly. HTTP works for editing;
recording requires trusted HTTPS because of browser microphone rules. A LAN
certificate or the remote HTTPS entry provides it. The kernel contains no VPN,
NAT traversal, certificate authority, hosted account service or custom encryption.

The source picker is confined to the folder selected at startup. It creates
bindings through authenticated local owner routes. Guests receive only the
selected context; they cannot name arbitrary paths or execute code through tasks.
Adapters are trusted installed code, not a sandboxed plugin marketplace.

## Browser persistence and uploads

IndexedDB stores raw editor state, the submission UUID, queued payload and upload
identities. The UI reports a draft as saved only after its latest snapshot commits.
Incomplete fields are retained independently of result validation. Submitted
payloads remain fixed while a retry is pending.

Binary uploads declare UUID, length, media type and SHA-256. Chunks are at most
1 MiB. The server fsyncs each chunk before committing its byte offset. Retrying an
identical chunk is harmless; an uncommitted file tail is truncated on resumption.
Completion verifies the whole file. Submission copies finalized assets into its
own immutable storage. Closed/expired invitations' upload staging is reclaimed
on the next host start; submissions and receipts remain.

AudioWorklet also persists capture fragments while recording. After interruption,
contiguous fragments can be downloaded as recovered audio. They are not passed
off as a complete take; the contributor records a new full take for submission.

## Versions and limits

HTTP protocol remains v2. Schema v3 migrates v2 in a transaction, retaining old
invitations and decisions; a SQLite backup is made before migration. The original
v1 `coat.sqlite3` is left untouched and requires a deliberate importer. Schema
migration never replays accepted effects. A newer unsupported database fails
explicitly.

Current bounds: 4 MiB for text/JSON/CSV/subtitle/image source snapshots, 24 MiB of assets per submission, 60 seconds per recording task,
20 submissions per task, 50 invitations per task, 32 members per composition,
and 128 MiB per proposed output set. These support bounded contributions rather
than whole-project replication. Text is UTF-8, CSV is comma-delimited with a
header, JSON fields are existing scalar object leaves, and annotations are
rectangles. Domain-specific limits live in the adapters.

## Design and evidence

> Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.

Keep meaningful form labels, access scope, conflicts and recovery actions. Put
IDs, digests and diagnostics under details. Group source, contribution and review
so their relationship is visible without repeated explanation.

Validation follows the whole implementation: contract regressions, ten complete
remote workflows under four conditions, output oracles, installed-package checks,
rendered UI review and platform CI. Each kind of evidence has its own limits;
see [verification](verification.md). Live coediting, automatic rebasing, arbitrary
external effects and an LLM planner are outside this kernel release.
