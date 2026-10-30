# COAT v2 implementation contract

The authoritative design is [docs/kernel-design.md](docs/kernel-design.md).
The protocol is independent of audio, any particular model, and any transport.
All active adapters use one kernel and one application journal.

## Runtime and version boundary

Python 3.11+, SQLite, Starlette/Uvicorn, HTTPX, Pillow, browser JavaScript and
AudioWorklet. `coat start FOLDER` opens the local owner interface; its bearer token
is passed in a fragment, stored in sessionStorage and removed from the address.
Share only `/c/TOKEN` invitation links. The separate guest listener has no owner
routes. Funnel or a configured HTTPS origin exposes that guest listener.

Protocol v2 stores state in `kernel.sqlite3` under the platform user data directory
(or `--data-dir`). Database schema v3 backs up and migrates schema v2, preserving
existing invitation tokens and historical decisions. No accepted effects are replayed; the earlier alpha's
`.coat/coat.sqlite3` is preserved and is not automatically migrated. Retired
`/api/owner` and `/api/guest` routes return 410. Create new v2 invitations.

## Data and authority

A public task has `protocol_version: 2`, `id`, `kind`, `adapter_version`, `title`,
`instructions`, `context`, `result_schema`, `workspace`, `assets`, `status`,
`created_at`, and `expires_at`. Asset descriptors include `id`, `media_type`,
`size`, `sha256`, and a scoped `url`. Owner responses also include `guest_url`,
`source_binding`, `invitations`, `source`, and `submissions`. Task-list HTTP responses
omit the private snapshot binding to avoid repeatedly transferring whole sources.
Guest responses never include private bindings, local paths or other submissions;
they additionally identify the current invitation and its contributor label.

A contribution is immutable typed `result` data plus named `assets`, contributor,
note, and a UUID `submission_key`. A repeated key from the same invitation with identical content returns
the original ID; reusing it for different content returns 409. A failed upload
must retry the exact same payload, rather than generating a new key.

New clients upload binary chunks and submit `{ "take.wav": {"upload_id": "UUID"} }`.
Legacy `{ "take.wav": {"media_type": "audio/wav", "data_base64": "..."} }` remains
supported. Paths never come from asset names. The kernel chooses
private asset locations and verifies content digests. Private source bindings
are created through the local CLI/SDK or authenticated localhost source-selection
routes. The generic task endpoint and all guest routes reject supplied bindings.

## HTTP operations

Owner routes require `Authorization: Bearer OWNER_TOKEN`. Browser writes must
come from the configured origin. No permissive CORS is enabled.

| Method and route | Input / output |
| --- | --- |
| `GET /api/health` | Version, listener role and local-only status; guest responses omit owner connection details |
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
| `GET /api/v2/owner/sources?path=...` | Browse the configured workspace root |
| `POST /api/v2/owner/sources/inspect` | `{path}` → available scope and editor data |
| `POST /api/v2/owner/sources/tasks` | `{path,scope,config?,title,instructions?,guide_path?}` → bound task |
| `GET /api/v2/owner/sources/image?path=...` | Image preview within the configured root |
| `GET /api/v2/owner/connection` | Current entry mode, state and origin |
| `POST /api/v2/owner/connection` | `{mode:"remote"\|"lan"\|"custom",url?}` or `{action:"stop"}` |
| `POST /api/v2/owner/tasks/TID/invitations` | `{label}` → independently revocable invitation |
| `POST /api/v2/owner/invitations/IID/revoke` | Close only this invitation |
| `POST /api/v2/owner/compositions` | `{selections:[{task_id,submission_id,options?}]}` → saved combined preview |
| `POST /api/v2/owner/operations/OID/accept` | `{}` → decide all members and apply that saved plan |
| `POST /api/v2/owner/operations/OID/open` | `{index}` → ask the host OS to open an applied output |
| `GET /api/v2/guest/TOKEN` | Explicitly shared task |
| `GET /api/v2/guest/TOKEN/assets/AID` | Asset from this invitation only |
| `POST /api/v2/guest/TOKEN/submissions` | `{submission_key,contributor,note?,result,assets?}` → `{id,status}` |
| `GET /api/v2/guest/TOKEN/receipts` | This invitation's submission decisions and delivery states |
| `POST /api/v2/guest/TOKEN/uploads` | `{id,size,sha256,media_type}` → saved offset and chunk size |
| `GET /api/v2/guest/TOKEN/uploads/UUID` | Upload offset/state for resumption |
| `PUT /api/v2/guest/TOKEN/uploads/UUID` | Binary chunk; `Upload-Offset` header required |
| `POST /api/v2/guest/TOKEN/uploads/UUID/complete` | `{}` → verify length/digest and finalize |

Responses use JSON except asset downloads. Errors are `{error,code}` with a
non-2xx status. JSON body limit is 40 MiB; binary chunks are limited to 1 MiB. Combined submitted
assets are limited to 24 MiB. Upload UUIDs are scoped to one invitation. Duplicate JSON keys, nonfinite numbers,
unsupported schemas, unknown adapter versions and unknown fields are errors.
Revoked or expired capabilities cannot read context/assets or submit again.
The local filesystem is accessible only to trusted adapters and the owner.

## Preview, review, and recovery

A preview returns an `id` (also the operation ID), `summary`, saved `options`,
`outputs` (paths, sizes, SHA-256 values), and `status: prepared`. It publishes
nothing to the destination. Accept must refer to this exact task/submission's
saved preview. Contributions and accepted review parameters cannot be edited.

Combined previews persist every member's task/submission digest. One acceptance
transaction decides every member; all receive the same operation outcome. The
single-submission review endpoint cannot accept a multi-member plan. Compatible
changes must share an adapter version, source and base digest. There is no
cross-domain composition or automatic conflict resolution.

A submission's `status` is `pending`, `accepted`, or `rejected`. Its separate
`application` reports the operation status and output receipts. An accepted
contribution can still have a failed, conflicting, or interrupted delivery.

Adapters compute output bytes and source-version checks. The kernel stages the
bytes, persists the plan, checks versions/digests again, claims the operation in
SQLite, and exclusively publishes new files. Original source files are never
overwritten. Multi-file output can be partially published if interrupted;
recovery verifies hashes before adopting/completing it. Conflicting existing
files are never overwritten. Recovery does not recompute an adapter plan. Startup automatically resumes
interrupted `applying` operations; owner recovery remains available for inspection
and explicit retry. Multi-file delivery is not atomic as a group.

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

### `csv.cells`, version 1

Local binding: `{path:"/absolute/data.csv",cells:[[0,1],[1,1]]}`; row indices
refer to data rows, excluding the header, and both indices are zero-based.
Config optionally supplies `numeric:["0:1","1:1"]`. Result:
`{values:{"0:1":22.25,"1:1":24.5}}`. Select 1–128 distinct cells in a rectangular
UTF-8 comma-separated file with a header. Output preserves cell values outside
the selected scope, not original CSV quoting. Options must be empty.

### `subtitle.cues`, version 1

Local binding: `{path:"/absolute/captions.srt",cue_ids:["1","2"]}`. IDs are cue
ordinals in parsed source order. Config and options are empty. Result:
`{values:{"1":"Hello","2":"Goodbye"}}`. Select 1–128 cues in UTF-8 SRT or VTT.
Timing and unselected bytes are preserved; result text cannot introduce timing
lines or new blank-line-separated cue blocks.

### `image.annotate`, version 1

Local binding: `{path:"/absolute/design.png"}`. Config and options are empty.
Context contains image dimensions and a scoped `image` asset. Result:
`{annotations:[{x:40,y:30,width:120,height:80,label:"Align this card"}]}`.
Each rectangle must lie within the image; coordinates use source-image pixels.
The image remains unchanged. Output is a JSON sidecar with image hash, dimensions
and annotations. A combined result adds contributor/submission attribution.

## Extension contract

`coat.contracts.Adapter` has `kind`, integer `version`, and:

```python
prepare(config, assets, binding=None) -> PreparedTask
validate_result(context, result, assets) -> None
plan(context, binding, result, assets, options, operation_id, export_dir) -> PreparedChange
# Optional:
compose(selections: list[Selection], operation_id, export_dir) -> PreparedChange
```

`plan` returns summary, `SourceCheck` values and `Write` values. It computes data
without publishing it. Register an instance in `coat.registry.Registry` and
inject that registry into `Store`; no kernel switch statement is needed.
Adapters are trusted installed Python code, not remotely supplied plugins.
A renderer may be registered separately; unrecognized renderers use a schema
and JSON editor fallback. No task-supplied script or HTML executes.
