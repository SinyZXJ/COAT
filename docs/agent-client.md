# Agents use the same contract

COAT runs without a model. A human and a program submit the same typed result;
owner review and application remain the same operations. Markdown rules can
help an agent use the API, but authorization and integrity are enforced in code.

## Remote contribution

```python
import uuid
from coat.client import Client

key = str(uuid.uuid4())  # Persist this before sending; reuse it for exact retries.
with Client(invitation_url) as client:
    task = client.task()
    # Read task["context"] and task["result_schema"] before producing a result.
    receipt = client.submit(
        {"replacement": "A clearer passage."},
        "Assistant",
        key=key,
    )
    print(receipt, client.receipts())
```

The same operation is available as:

```sh
coat contribute "$INVITATION_URL" --result result.json --name Assistant --key "$SUBMISSION_UUID"
```

This client accesses only the invitation over HTTP(S), never the host's database
or filesystem. TLS certificates are verified by default. For assets, call
`client.upload(path, media_type, upload_id=stable_uuid)` and pass its returned
reference in `assets`. Reusing the upload UUID resumes from the committed offset.
The CLI derives stable upload IDs from the submission UUID and each asset name.

The client surfaces connection failures so a caller can choose its retry policy.
Keep the UUID, contributor, note, result and asset content unchanged until the
receipt is confirmed. New work needs a new UUID. Browser clients implement this
persistence and retry lifecycle automatically with IndexedDB.

## Owner and extension APIs

A trusted local integration can create a `Store`, register an adapter and bind
selected local source data. The localhost owner HTTP interface exposes the same
source selection and review workflow as the browser. Owner authorization is
separate from invitation access.

A combined preview takes `{task_id, submission_id, options}` selections. The
owner inspects it and accepts its operation ID. An agent may take owner actions
only within authority actually granted to it; possession of an owner token does
not let COAT infer human intent.

See [CONTRACT.md](../CONTRACT.md) for endpoints and
[`contracts.py`](../coat/contracts.py) for adapter interfaces. This release does
not include an MCP server, LLM planner or installed agent skill. Those can wrap
the API without creating another route for applying effects.
