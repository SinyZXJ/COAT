# COAT

**Collab, anytime, anywhere.**

Invite someone into a small part of your work. They contribute in a browser;
you review the result and bring it back to your project.

Record a harmony, revise a paragraph, check a scene attribute, translate subtitles,
or mark up a design. Each uses the same collaboration kernel. Humans and agents
use the same contract.

**0.3 alpha.** The [verification report](docs/verification.md) separates automated
network simulations from real devices and native application checks.

![A synthetic recording contribution in the COAT browser workspace](docs/images/recording.png)

## Start

On Windows, download `coat.exe` from the [alpha release](https://github.com/SinyZXJ/COAT/releases/tag/v0.3.0a1),
then run it against your project folder in PowerShell:

```powershell
.\coat.exe start "C:\Projects\Song"
```

On Linux, macOS or Windows with Python 3.11 or newer:

```sh
python -m pip install "git+https://github.com/SinyZXJ/COAT.git"
coat start /path/to/your/project
```

The workspace opens in your browser. Open a file, choose what to share, and create
an invitation. Use **Share → Remote** to connect through Tailscale Funnel; send
only the invitation link. Contributors need a browser, without a COAT installation
or Tailscale account. Keep COAT running while they connect or send their work.

The host needs [Tailscale](https://tailscale.com/download) signed in, with Funnel
enabled for that device. COAT shows the setup link when needed. You do not need
to rent a server or forward a router port. Funnel is an external network service:
its availability and limits still apply. COAT stops only the tunnel it started.

On the same network, use **Share → Local network**. HTTP supports text, fields,
subtitles and annotations; browser recording needs trusted HTTPS. Use the remote
entry for recording, or supply a trusted LAN certificate:

```sh
coat start /path/to/project --lan --lan-url https://studio.example:8766 \
  --cert certificate.pem --key private-key.pem
```

The owner interface stays on localhost. Private source files and administrative
routes are not served from the guest listener. [Connection details](docs/connections.md).

## Contribute, review, return

1. The owner selects a passage, fields, cells, cues, image, or Audition recording region.
2. Each collaborator receives a separate invitation. Closing one leaves the others open.
3. Contributors work in their browser. Drafts persist on that device; uploads resume,
   and a lost submission response can be retried without creating a duplicate.
4. The owner selects contributions and reviews one saved combined result.
5. Acceptance publishes a new file or session copy. The original remains intact.

Contributions from the same source version can be combined when their scopes are
compatible. Overlapping text, field, cell or cue changes need an explicit choice.
A changed source produces a conflict instead of a silent merge.

| Work | Shared scope | Returned result |
| --- | --- | --- |
| Writing or code | Selected UTF-8 passage | New file; outside bytes preserved |
| JSON or a scene graph | Existing scalar fields | New JSON; other values preserved |
| Audition | Selected guide WAV and timing | New SESX with one or more takes |
| CSV | Selected cells | New table; other cell values preserved |
| SRT / VTT | Selected cue text | New subtitles; timing and other bytes preserved |
| PNG / JPEG | Image | Annotation JSON beside the unchanged image |

For Audition, save the session and export the selected accompaniment as PCM WAV
at its sample rate. COAT records against that guide and lets the owner adjust
alignment. **Native Audition playback and real microphone quality remain separate
acceptance checks.** See the [supported session subset](docs/audition.md).

## The kernel

```mermaid
flowchart LR
    Source[Local source and scope] --> Task[Shared task]
    Task --> Invitation[Separate invitations]
    Invitation --> Human[Browser]
    Invitation --> Agent[Agent client]
    Human --> Contribution[Immutable contributions]
    Agent --> Contribution
    Contribution --> Preview[Saved combined preview]
    Preview --> Review[Owner acceptance]
    Review --> Journal[Durable publication]
    Journal --> Output[New files and receipts]
```

[`coat/kernel`](coat/kernel) owns authority, submissions, uploads, composition
membership, saved plans and recovery. [Adapters](coat/adapters) interpret a source
and compute a change. The kernel publishes the exact reviewed bytes; it does not
ask an agent to reconstruct them after acceptance.

One file is published atomically. A group of files has a recovery journal, not a
cross-filesystem transaction. Interrupted delivery resumes from the saved plan
at startup; conflicting sources or outputs remain visible for owner review.

There is no LLM dependency. An agent is another contributor, not an alternate
route around review. Use the [Python client or CLI](docs/agent-client.md), or the
[HTTP contract](CONTRACT.md). A new adapter can register without editing the kernel.

## Develop and verify

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
node tests/recorder-worklet.test.cjs
node tests/selection.test.cjs
python -m build
python scripts/installed_check.py
```

For the full ten-scenario evaluation, with Docker and OpenSSL installed:

```sh
python scripts/simulation_setup.py
docker compose -p coat-evaluation -f scenarios/compose.yaml up --build -d
python -m scenarios.run --repetitions 3
docker compose -p coat-evaluation -f scenarios/compose.yaml down
```

The participants have separate containers and Chromium profiles. HTTPS, slow
connections, lost responses and host crashes are exercised across the same ten
workflows. Outputs, screenshots and a report stay in ignored `.coat/simulation/`.
These are synthetic collaborations, not a user study.

[Design](docs/kernel-design.md) · [Verification](docs/verification.md) ·
[Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
