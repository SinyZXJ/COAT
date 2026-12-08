<div align="center">

<img src="docs/readme/hero.png" width="860" alt="The COAT mascot, a mouse in a blue raincoat, beside the coat wordmark.">

**Collaborate, anytime, anywhere, anyway.**

English · [简体中文](README.zh-CN.md)

[![Verify COAT](https://github.com/SinyZXJ/COAT/actions/workflows/ci.yml/badge.svg)](https://github.com/SinyZXJ/COAT/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-003E87)](pyproject.toml)
[![Release 1.0.0rc1](https://img.shields.io/badge/release-1.0.0rc1-8FD3F0)](docs/roadmap.md)
[![Apache-2.0 license](https://img.shields.io/badge/license-Apache--2.0-F2C21B)](LICENSE)

[Quick start](#quick-start) · [How it works](#how-it-works) · [Formats](#what-you-can-share) · [A robot cell](#a-real-run-one-robot-cell-seven-people) · [Build your own](#build-your-own-workflow) · [FAQ](#faq)

</div>

COAT is a self-hosted framework for building collaborative workflows. You decide which part of a project someone can work on, what they may send back, and how an accepted contribution becomes a file. COAT provides the invitation, the guest's workspace, your review and the delivery back to the project.

Run the host where your project files live. Guests join from a browser or a phone, with no install and no account. Scripts and AI agents join through the same invitation, with the Python client or the CLI.

<p align="center"><img src="docs/readme/examples.png" width="860" alt="Three invitations: a guest translates one subtitle line on a phone, records a take over a guide track, and sends back a revised slide deck."></p>

> [!IMPORTANT]
> The owner workspace listens on `127.0.0.1` only. Share the **guest** port (default `8766`) and never the owner port. Anyone holding an invitation link can open that one task until it expires or you close it.

## Quick start

### 1. Start a host

Use Python 3.11 or later. From the repository root, create an environment with `python -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` on macOS or Linux. Then install COAT and point it at an existing project folder.

```sh
python -m pip install .
coat start "path/to/your/project"
```

For the Raincoat interface on Windows, use `COAT-Windows-first-use.zip` from the **v1.0.0rc1** prerelease. Extract the entire ZIP and drop your project folder onto `coat.exe`. The older v0.3.0a2 build has the previous interface. Until the RC is published, you can build the ZIP from this checkout. [RC release and downloads](https://github.com/SinyZXJ/COAT/releases/tag/v1.0.0rc1) · [Local build instructions](docs/verification.md#first-use-browser-regression)

<details>
<summary>Run the host on a server over SSH</summary>

From your computer, connect with `ssh -L 127.0.0.1:8765:127.0.0.1:8765 user@your-server`. In that session, activate the server's COAT environment and run `coat start "/path/to/project" --no-browser`. Open the private URL printed in the terminal in your own browser and keep the SSH session open. Guests use the separate invitation link described below.

</details>

### 2. Invite someone

The private owner workspace opens on localhost. Choose **New invitation**, pick a file and the part to share, and write the request. Then choose **Connect to share** and select how the guest will reach the host.

| Where the guest connects from | Host setup |
| --- | --- |
| The same local network | Choose **Local network**. |
| Another network | Sign in to Tailscale on the host, choose **Remote**, and enable Funnel when prompted. Guests need no Tailscale. |
| An existing HTTPS service | Forward your proxy or tunnel to the **guest** port (default `8766`), preserve the Host header and choose **Existing HTTPS address**. |

Send the URL from **Copy invitation link** to the person it is for. Recording from another device needs trusted HTTPS and microphone permission. [Connection guide](docs/connections.md)

### 3. Review and accept

Contributions arrive in **Your work**. Choose **Preview selected** to see the exact output, then **Accept and return**. COAT writes a new file beside the original and records the outcome in a receipt the guest can check. Keep the host running until delivery.

<details>
<summary>Try it with the subtitle example</summary>

Run `coat start examples/first-invitation.srt` from the repository root and invite someone to translate the first cue. They enter the translation beneath the original line and click **Send translation**. **Draft saved on this device** means the work is still local. **Received by the owner** confirms submission. In **Your work**, choose **Preview selected**, then **Accept and return** to write the new SRT beside the original.

<img src="docs/images/subtitle-invitation.png" width="680" alt="Guest editing one subtitle cue, with the original text above the translation and the send button below">

</details>

## How it works

<p align="center"><img src="docs/readme/architecture.png" width="860" alt="You reach the owner app on 127.0.0.1. Guests, scripts and agents reach a separate guest app by LAN, tunnel or HTTPS, which cannot call the owner app. Both use the kernel: submit, preview, you accept, publish, receipt. Adapters plug into the kernel, and an accepted result lands as a new file beside the original in your project folder."></p>

**Two apps, one kernel.** The owner app binds to localhost. A separate guest app serves scoped invitations and has no owner routes, even if presented with the owner token. Each guest receives only the context you selected, which can be one field or a whole file. Source paths stay on the host.

**The kernel** handles what every workflow shares. Submissions are kept as sent, with SHA-256 integrity data. A preview is saved as one operation before you decide, so acceptance publishes exactly what you reviewed. COAT checks that the source has not changed, then writes each output to a temporary file, fsyncs it and links it in beside the original. Existing paths are never overwritten. A journal lets an interrupted publish resume on restart. [Kernel design](docs/kernel-design.md) · [HTTP protocol](CONTRACT.md)

**Adapters** handle what varies by file type. An adapter prepares the context and assets a guest needs, picks an editor, validates submissions and calculates the output you preview. Compatible contributions to the same source, such as different cells or subtitle cues, can be combined into one review. [Adapter interfaces](coat/contracts.py)

## What you can share

<p align="center"><img src="docs/readme/formats.png" width="860" alt="Twenty file formats that returned through COAT in sample trials: XLSX, DOCX, PPTX, PDF, IDML, SRT, WebVTT, SESX, WAV, JPEG, PNG, CSV, JSON, TXT, Markdown, HTML, TeX, GeoJSON, PO and XLIFF, plus a tile for adding your own with an adapter."></p>

| Built-in workflow | What the guest contributes | What you receive |
| --- | --- | --- |
| Subtitle translation · SRT, WebVTT | New wording for selected cues | A subtitle copy with the original timing |
| Recording · Audition SESX and PCM WAV | A take recorded against a guide | A session copy with the take on the timeline, and its WAV |
| Data collection · XLSX, CSV, JSON | Values for selected cells or fields | An updated workbook, table or JSON copy |
| Copy editing · DOCX, IDML, UTF-8 text | Edits to selected passages | A DOCX with tracked edits, a revised IDML package or a text copy |
| File review · PPTX, PDF, JPEG, PNG | A complete revision, a replacement image or marked regions | The approved file or a separate JSON annotation file |

Whole-file invitations share embedded material too, including speaker notes, PDF comments and image metadata. [20-format sample results](docs/research/format-trial.zh-CN.md) · [Document and image returns](docs/research/file-returns.zh-CN.md) · [Audition guide](docs/audition.md)

## A real run: one robot cell, seven people

A new part, Bracket B-17, arrives at a robot arm cell. Getting the arm to pick it up takes work from six people and one tuning agent, each on a different file. Nobody needs repository access, and nobody gets the whole project.

<p align="center"><img src="docs/readme/robot-story.png" width="860" alt="Six panels: the new bracket on the cell's table; the owner's list of seven invitations; Mei marking grip regions on a camera frame; Arjun and Lena editing the grip fields and the tool offset; the owner reviewing the motion change before accepting it; the arm gripping the bracket where Mei marked."></p>

| | Who | The piece they saw | Workflow |
| --- | --- | --- | --- |
| <img src="docs/readme/avatar-mei.png" width="40" alt=""> | **Mei** | One frame from the top camera | Mark the regions to grip |
| <img src="docs/readme/avatar-arjun.png" width="40" alt=""> | **Arjun** | Three fields of `workcell.json` | Grip width, grip force, operator-door keep-out |
| <img src="docs/readme/avatar-lena.png" width="40" alt=""> | **Lena** | The `tool_offset` block of `calibration.yaml` | Offset for the new fingers |
| <img src="docs/readme/avatar-agent.png" width="40" alt=""> | **Tuning agent** | The `motion` block of the same file | Slower limits, sent with the Python client |
| <img src="docs/readme/avatar-tomas.png" width="40" alt=""> | **Tomás** | Morning rows of `trials.xlsx` | Results of trials 1–2 |
| <img src="docs/readme/avatar-kofi.png" width="40" alt=""> | **Kofi** | Afternoon rows of `trials.xlsx` | Results of trials 3–4 |
| <img src="docs/readme/avatar-sara.png" width="40" alt=""> | **Sara** | One step of `line-instructions.docx` | Operator step for B-17, returned as a tracked edit |

Every piece came back as a new file beside its source. The originals were not touched.

<p align="center"><img src="docs/readme/folder.png" width="860" alt="The Arm cell 3 folder: five originals, each with a returned COAT copy beside it, labelled with the people who contributed."></p>

<sub>The arm and the part are a simulated scene. The invitations, submissions, reviews and returned files above come from a real COAT run.</sub>

## Build your own workflow

**Use an existing task.** If a built-in workflow already accepts the result you need, select it in **New invitation**, choose the source and scope, and write the request. A supplier confirming prices and a store reporting stock can both use the table workflow, each seeing only the cells they should fill in.

**Add a task type.** When your project needs its own rules or output format, install a trusted Python adapter on the host. An adapter for the file picker has a unique `kind`, a `version`, and a `file_workflow` declaration for the action name and file extensions.

| Implement | Workflow decision |
| --- | --- |
| `inspect_source` and `prepare` | What can the owner share? What context, assets, editor and result schema does the guest receive? |
| `validate_result` | Which values and attachments make a valid contribution? |
| `plan` | What will the owner review, which source version must still match, and which files will approval produce? |

Register the adapter class or factory in your package's `pyproject.toml`. Run `python -m pip install ./my-workflow` in COAT's environment and restart the host; the new action appears under **New invitation**. You can reuse a built-in editor or the generic JSON editor. [Extension guide](CONTRIBUTING.md#adapters)

```toml
[project.entry-points."coat.adapters"]
project-review = "my_workflow:ProjectReview"
```

The [brief extension](examples/brief-extension) is a complete example that shares only the title of a project brief. With COAT installed, run the following from the repository root, choose **Revise a brief title** and open `launch.brief`. On acceptance you get a new `.brief` file with the revised title and your original private notes.

```sh
python -m pip install ./examples/brief-extension
coat start examples/brief-extension
```

**Let scripts and agents contribute.** COAT runs without a model. A program submits the same typed result a person does, and your review stays the same. The client reaches only the invitation over HTTP(S), never the host's database or files.

```python
import uuid
from coat.client import Client

key = str(uuid.uuid4())  # Persist this before sending; reuse it for exact retries.
with Client(invitation_url) as client:
    task = client.task()  # Read task["context"] and task["result_schema"] first.
    receipt = client.submit({"replacement": "A clearer passage."}, "Assistant", key=key)
```

The same operation from a shell is `coat contribute "$INVITATION_URL" --result result.json --name Assistant --key "$SUBMISSION_UUID"`. [Python and CLI clients](docs/agent-client.md)

## FAQ

<details>
<summary>Do guests need to install anything?</summary>

No. A guest opens the invitation link in a browser, on a computer or a phone. Drafts are kept on their device until the host confirms receipt, so a dropped connection does not lose work.

</details>

<details>
<summary>Can COAT overwrite my files?</summary>

No. An accepted result is published as a new file beside the original, and existing paths are never overwritten. If the source changed after the invitation was made, you see a conflict and can issue a fresh invitation.

</details>

<details>
<summary>Can an AI agent take part?</summary>

Yes, through the same invitation and the same contract as a person, with the Python client or the CLI. Authorization and integrity are enforced in code. This release does not include an MCP server, an LLM planner or an installed agent skill; those can wrap the API without adding another route for applying changes.

</details>

<details>
<summary>What are the limits?</summary>

COAT is built for bounded contributions, not for replicating a whole project. Current bounds include 24 MiB of assets per submission, 60 seconds per recording task, 20 submissions and 50 invitations per task. Live coediting and automatic rebasing are outside this release. [Versions and limits](docs/kernel-design.md#versions-and-limits)

</details>

## Documentation

- [Kernel design](docs/kernel-design.md): data model, composition, publication and recovery
- [HTTP protocol](CONTRACT.md): owner and guest endpoints
- [Connections](docs/connections.md): local network, Tailscale Funnel and existing HTTPS
- [Python and CLI clients](docs/agent-client.md): contributing from code
- [Audition guide](docs/audition.md): recording workflows
- [Verification](docs/verification.md): what is tested, and how
- [Release roadmap](docs/roadmap.md)
- [Contributing](CONTRIBUTING.md): development setup and adapters

## License

COAT code is licensed under Apache License 2.0. The COAT name and logo are trademarks. The logo and mascot artwork are © jingjing, all rights reserved. The three Raincoat fonts use the SIL Open Font License 1.1. [License](LICENSE) · [Attribution and earlier releases](NOTICE) · [Font licenses](FONT-LICENSES.txt)

<div align="center">

<img src="docs/readme/mascot.png" width="80" alt="">

</div>
