# Contributing to COAT

COAT gives a bounded contribution a workspace and a reviewed route back to its
source. Audio, text and fields are examples of a shared kernel, not separate
collaboration engines.

## Design

> Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.

Use the layout to connect the task, contribution and next action. Remove repeated
explanations and decorative labels; keep meaningful form labels, accessibility,
access scope and errors. Show technical metadata only where it helps a decision
or under details. Follow [the project instructions](AGENTS.md).

## Development

Python 3.11+; no third-party runtime dependencies. Node.js is optional for the
AudioWorklet tests. Run:

```sh
python3 -m unittest discover -s tests -v
node tests/recorder-worklet.test.cjs
python3 examples/evaluate.py
```

Keep local source bindings, capability tokens, recordings and evaluation
outputs inside ignored `.coat/` storage. Do not commit personal media or tokens.

## Adding an adapter

Implement the Protocol in `coat/contracts.py`, register a trusted instance with
`Registry`, and use `Store(..., registry=registry)`. `prepare` explicitly selects
shared context; `validate_result` enforces domain constraints; `plan` returns
exact proposed bytes and version checks without publishing destination files.
The kernel owns permissions, submission identity, preview, review and recovery.

Provide an actual round-trip test with a representative fixture. Check both
what changes and what must remain intact. Include source-change and invalid
result cases. A renderer is optional: the generic JSON workspace can serve a
new result contract, while a tailored editor can improve the human experience.

Document limits precisely. File-format checks do not establish native app
compatibility, synthetic audio does not establish recording quality, and a
successful programmatic task does not establish human usefulness.

Read [the design](docs/kernel-design.md) and [protocol contract](CONTRACT.md).
