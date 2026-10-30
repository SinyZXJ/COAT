# Agents are clients of the collaboration contract

COAT does not call a model or require a prompt to run. A person and a program
submit the same typed contribution. The task's result schema communicates the
allowed result; context and asset access communicate its scope. Review and
application remain owner operations.

A local agent can use the CLI:

```sh
python3 -m coat adapters
python3 -m coat text invite --file draft.txt --start 0 --end 42 \
  --title 'Polish this passage' --instructions 'Keep the meaning.' --json
python3 -m coat submit --token INVITATION_TOKEN --contributor Assistant \
  --result replacement.json --key A_UUID_KEPT_FOR_RETRIES
python3 -m coat preview TASK_ID SUBMISSION_ID
python3 -m coat review TASK_ID SUBMISSION_ID --accept PREVIEW_ID
python3 -m coat operation PREVIEW_ID
```

`replacement.json` is an object such as `{"replacement":"A clearer passage."}`.
The displayed identifiers are placeholders, not live capabilities. The CLI
opens the local state directory; a remote contributor uses HTTP instead.

HTTP clients first GET `/api/v2/guest/TOKEN`, read `context`, `result_schema` and
asset descriptors, then POST the typed result to `/submissions`. They do not
need the owner token. Keep one UUID and exactly the same payload until its
submission receipt is confirmed. A changed contribution needs a new UUID.
Never infer the existence of private fields or attempt paths outside the shared
asset URLs. The server enforces the boundary independently of these directions.

The owner creates a preview, inspects its summary and output destinations, then
accepts that preview ID. An agent should only take owner actions within the
authority the person has granted it. COAT enforces bearer authorization, scope,
immutable decisions, versions and output integrity; it cannot determine whether
a holder of the owner token has human consent.

This release has a Python SDK, CLI and HTTP API. It does not include an MCP server,
an LLM planner, a generated-interface sandbox, or an installed agent skill.
Those can wrap this API without adding an alternate application path.
