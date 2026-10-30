# COAT v2 implementation contract

The authoritative design is [docs/kernel-design.md](docs/kernel-design.md).
The protocol is independent of audio, any particular model, and any transport.
All active adapters use one kernel and one application journal.

## Runtime and version boundary

Python 3.11+ standard library, SQLite, browser JavaScript and AudioWorklet.
`python3 -m coat serve` prints a private owner URL containing a bearer token in
its fragment. Share only per-task `/c/TOKEN` invitation links.

Protocol v2 stores state in `.coat/kernel.sqlite3`; the earlier alpha's
`.coat/coat.sqlite3` is preserved and is not automatically migrated. Retired
`/api/owner` and `/api/guest` routes return 410. Create new v2 invitations.

## Data and authority

A public task has `protocol_version: 2`, `id`, `kind`, `adapter_version`, `title`,
`instructions`, `context`, `result_schema`, `workspace`, `assets`, `status`,
`created_at`, and `expires_at`. Asset descriptors include `id`, `media_type`,
`size`, `sha256`, and a scoped `url`. Owner responses also include `guest_url`,
`source_binding`, and `submissions`. Guest responses never include these fields.

A contribution is immutable typed `result` data plus named `assets`, contributor,
note, and a UUID `submission_key`. A repeated key with identical content returns
the original ID; reusing it for different content returns 409. A failed upload
must retry the exact same payload, rather than generating a new key.

Submitted assets use `{ "take.wav": {"media_type": "audio/wav",
"data_base64": "..."} }`. Paths never come from asset names. The kernel chooses
private asset locations and verifies content digests. Private source bindings
are created only through the local CLI/SDK, never HTTP.

## HTTP operations

Owner routes require `Authorization: Bearer OWNER_TOKEN`. Browser writes must
come from the configured origin. No permissive CORS is enabled.

| Method and route | Input / output |
| --- | --- |
| `GET /api/health` | Version, configured origin, local-only status |
| `GET /api/v2/owner/adapters` | Installed kind/version pairs |
| `GET /api/v2/owner/tasks` | `{tasks: [...]}` |
| `POST /api/v2/owner/tasks` | `{kind,adapter_version,title,instructions,config,assets?,expires_at?}` → task |
| `POST /api/v2/owner/demo` | `{kind}` → explicitly synthetic/unbound example |
| `GET /api/v2/owner/tasks/TID` | Private owner task and submissions |
| `POST /api/v2/owner/tasks/TID/revoke` | Close the guest capability |
| `GET /api/v2/owner/tasks/TID/assets/AID` | Shared asset, owner authenticated |
| `GET /api/v2/owner/tasks/TID/submissions/SID/assets/AID` | Submitted asset, owner authenticated |
| `POST /api/v2/owner/tasks/TID/submissions/SID/preview` | `{options:{}}` → saved preview |
| `POST /api/v2/owner/tasks/TID/submissions/SID/review` | `{decision:"accepted",preview_id:PID,note?}` or `{decision:"rejected",note?}` |
| `GET /api/v2/owner/operations/OID` | Saved operation and current receipt |
| `POST /api/v2/owner/operations/OID/recover` | `{}` → verify/complete that operation, without parameter changes |
| `GET /api/v2/guest/TOKEN` | Explicitly shared task |
| `GET /api/v2/guest/TOKEN/assets/AID` | Asset from this invitation only |
| `POST /api/v2/guest/TOKEN/submissions` | `{submission_key,contributor,note?,result,assets?}` → `{id,status}` |

Responses use JSON except asset downloads. Errors are `{error,code}` with a
non-2xx status. HTTP body limit is 40 MiB. Duplicate JSON keys, nonfinite numbers,
unsupported schemas, unknown adapter versions and unknown fields are errors.
Revoked or expired capabilities cannot read context/assets or submit again.
The local filesystem is accessible only to trusted adapters and the owner.

## Preview, review, and recovery

A preview returns an `id` (also the operation ID), `summary`, saved `options`,
`outputs` (paths, sizes, SHA-256 values), and `status: prepared`. It publishes
nothing to the destination. Accept must refer to this exact task/submission's
saved preview. Contributions and accepted review parameters cannot be edited.

A submission's `status` is `pending`, `accepted`, or `rejected`. Its separate
`application` reports the operation status and output receipts. An accepted
contribution can still have a failed, conflicting, or interrupted delivery.

Adapters compute output bytes and source-version checks. The kernel stages the
bytes, persists the plan, checks versions/digests again, claims the operation in
SQLite, and exclusively publishes new files. Original source files are never
overwritten. Multi-file output can be partially published if interrupted;
recovery verifies hashes before adopting/completing it. Conflicting existing
files are never overwritten. Recovery does not recompute an adapter plan.

## Installed task types

### `text.replace`, version 1

Unbound configuration: `{text:"Selected passage",max_length:2000}`.
Local binding: `{path:"/absolute/source.md",start:10,end:45}`; configuration
then needs only `max_length`. Range is `[start,end)` in Unicode code points,
including BOM and both CRLF characters. Guest sees only the selected text.
Result: `{replacement:"New passage"}`. Options must be empty. Bound output
preserves exact bytes outside the selected interval and creates a new sibling
file. An unbound result exports `result.txt`.

### `json.fields`, version 1

Unbound config: `{fields:[{path:"/nodes/door/label",value:"door_01",
schema:{type:"string",maxLength:80},label:"Door label"}]}`.
Local binding: `{path:"/absolute/scene.json",pointers:["/nodes/door/label"]}`;
optional config `constraints` and `labels` map pointers to schemas/labels.
Result: `{values:{"/nodes/door/label":"North door"}}`.

Every invited field is required; no other path is accepted. Version 1 traverses
object keys to existing scalar leaves, with JSON Pointer escaping. Arrays,
containers, additions and deletions are excluded. Formatting is normalized on
output; values outside the allowed paths are preserved. Options must be empty.
Unbound output is a values map, not a reconstructed complete scene.

### `audio.record`, version 1

Config: `{bpm:120,bars:4,beats_per_bar:4,count_in_bars:1}` plus `guide.wav` asset.
Local binding: `{session_path:"/absolute/Song.sesx",start_seconds:16}`.
Result: `{take:"take.wav",timing?:{method,sample_rate,guide_start_frame}}`
plus `take.wav` asset. Review options: `{alignment_offset_ms:125}`; positive
moves the clip earlier. Raw PCM remains unchanged. Guide and take must share a
sample rate and duration within 100 ms plus one frame; maximum task 60 seconds.

Browser capture uses a shared audio-graph frame clock and excludes count-in.
Device latency still requires listening/manual adjustment. Bound output creates
a sibling SESX and media file; the receipt does not claim native Audition opening
or playback. An unbound result exports raw WAV; its preview records alignment.

## Extension contract

`coat.contracts.Adapter` has `kind`, integer `version`, and:

```python
prepare(config, assets, binding=None) -> PreparedTask
validate_result(context, result, assets) -> None
plan(context, binding, result, assets, options, operation_id, export_dir) -> PreparedChange
```

`plan` returns summary, `SourceCheck` values and `Write` values. It computes data
without publishing it. Register an instance in `coat.registry.Registry` and
inject that registry into `Store`; no kernel switch statement is needed.
Adapters are trusted installed Python code, not remotely supplied plugins.
A renderer may be registered separately; unrecognized renderers use a schema
and JSON editor fallback. No task-supplied script or HTML executes.
