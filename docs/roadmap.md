# COAT implementation gates

## Implemented in the v2 kernel

A shared lifecycle now serves timed recording, scoped text replacement and
selected structured-data fields. Public context, typed results, private binding,
saved preview and delivery receipt are distinct. Adapters calculate a change;
the core validates and publishes it. A test-only fourth adapter verifies that
registration does not require a new branch in the kernel.

The [design](kernel-design.md) records the scope and implementation sequence;
[verification](verification.md) distinguishes checked behavior from open gates.

## Next evidence, in order

1. **People:** several independent users complete the three workflows without
   being coached. Observe task setup time, misunderstood scope, and failed return.
2. **Real music:** a real microphone performance survives browser interruption
   and retries; generated SESX opens and plays correctly in native Audition.
3. **Remote:** two devices collaborate over HTTPS, including disconnect/retry.
4. **Source selection:** integrate explicit selection capture with an application,
   using its supported API or saved format. Avoid assuming arbitrary apps expose
   the same editing semantics.
5. **Version evolution:** add a deliberate v1 importer and migrations for future
   kernel versions; preserve historical receipts without replaying old actions.
6. **Agent ergonomics:** wrap the existing public contract in MCP/tool interfaces
   and optional planning instructions. Authority and application still go through
   the same kernel. Measure whether agents form useful, bounded requests.
7. **Additional effects:** a remote API adapter needs its own idempotency,
   revision and reconciliation evidence. The current new-file publisher must not
   be presented as an exactly-once engine for arbitrary external services.

## Explicitly outside this iteration

A hosted relay, accounts, a plugin marketplace, live coediting, arbitrary code
execution from task data, automatic source conflict merging, model training,
a generated-interface sandbox, and automatic hardware latency calibration.
