# COAT maturity review — 2026-10-27

Historical review before the 0.3 implementation. Current behavior and evidence
are recorded in [verification](verification.md) and [the architecture](kernel-design.md).

COAT is an experimental alpha with a working, locally tested collaboration
kernel. It is not yet a release that an unfamiliar user can install, use across
devices and upgrade with confidence. Kernel correctness, product usefulness,
distribution and community adoption are separate claims.

## Evidence and method

The sample is the first ten repositories on the live
[GitHub daily Trending page](https://github.com/trending), all languages, read on
2026-10-27 in Asia/Singapore. Trending is a changing popularity sample, not a
maturity ranking. A search-index snapshot differed from the live page, so the
list below uses the browser's live result. No star totals are used as quality
scores or growth predictions.

For every sampled repository, the official default-branch README, root files
and workflow directory were inspected through the GitHub connector. Selected
CI definitions were also read. This is a review of documented journeys and
visible engineering practices, not a code or security certification; upstream
software and pipelines were not executed for this review. REA is an additional
reference, not a member of this observed top ten.

## What the ten projects make concrete

| Order | Repository | Observable practice relevant to COAT |
| --- | --- | --- |
| 1 | [Hallmark](https://github.com/Nutlope/hallmark) | Finished visual examples, an installation command and explicit design checks. Its verify workflow validates references, themes and generated indexes. |
| 2 | [TradingAgents](https://github.com/TauricResearch/TradingAgents) | A named user workflow, a demo, CLI/package usage, dated release notes, package metadata and release-asset automation. |
| 3 | [ThinkRail](https://github.com/JetBrains/thinkrail) | A screenshot of the actual workbench and its output, explicit workspaces, contributor instructions, install scripts and browser/desktop test configurations. |
| 4 | [Cindy](https://github.com/makecindy/cindy) | Direct download entry, English/Chinese onboarding and explicit boundaries between the open client, hosted backend and sign-in-free mode. |
| 5 | [ECC](https://github.com/affaan-m/ECC) | Agent integration and installation are product surfaces. Package scripts validate skills, hooks, manifests and host compatibility; a pack smoke check is available. |
| 6 | [Impeccable](https://github.com/pbakaus/impeccable) | Named design actions, before/after evidence, an install/init path and deterministic checks. CI includes tests, builds and VS Code package validation. |
| 7 | [SkillSpector](https://github.com/NVIDIA/SkillSpector) | A concrete question, installable CLI, documented result formats and optional integrations. CI includes installed CLI execution and a Docker smoke test. |
| 8 | [Microduck](https://github.com/pollen-robotics/microduck) | Videos of actual behavior, separate owner/developer routes and simulation instructions; documented update, health-check and rollback behavior. |
| 9 | [OpenBot](https://github.com/nightly-labs/openbot) | Per-platform downloads, deployment instructions and a prominent development-preview boundary. Popularity does not imply a stable release. Its displayed license is PolyForm Noncommercial, so public source is not automatically equivalent to COAT's MIT terms. |
| 10 | [Agent Reach](https://github.com/Panniantong/Agent-Reach) | Capability discovery and explicit default/optional/experimental support levels. CI checks an actual wheel in a clean environment, multiple systems and an upgrade journey. |

All ten had package/build metadata and checked-in automation. The existence of
those files does not prove current green runs, native behavior or user success.
COAT need not copy their scale, dependencies, sponsor blocks or number of badges.

Selected implementation evidence:

- [Hallmark verification](https://github.com/Nutlope/hallmark/blob/main/.github/workflows/verify.yml)
- [ECC package scripts](https://github.com/affaan-m/ECC/blob/main/package.json)
- [Impeccable CI](https://github.com/pbakaus/impeccable/blob/main/.github/workflows/ci.yml)
- [SkillSpector CI](https://github.com/NVIDIA/SkillSpector/blob/main/.github/workflows/ci.yml)
- [Agent Reach install/upgrade CI](https://github.com/Panniantong/Agent-Reach/blob/main/.github/workflows/pytest.yml)

## REA: complete delivery around executable tools

[REA](https://github.com/morluto/rea) is a useful engineering reference because
its core includes executable CLI/MCP entrypoints, shared application workflows,
evidence models and provider boundaries. The
[skill](https://github.com/morluto/rea/blob/main/.agents/skills/reverse-engineer-anything/SKILL.md)
explains how to use tools; installing instructions alone does not install
engines or register a running MCP server.

- [Setup and diagnostics](https://github.com/morluto/rea/blob/main/docs/installation.md)
  include a reviewed change plan, dry-run, environment diagnosis, configuration
  preservation and backups. This addresses the user's existing environment.
- [Testing](https://github.com/morluto/rea/blob/main/docs/testing.md) distinguishes
  source tests, compiled CLI/MCP acceptance and installed-package verification.
  A [browser workflow](https://github.com/morluto/rea/blob/main/.github/workflows/real-browser.yml)
  exercises an actual browser rather than assuming unit tests prove integration.
- [Client verification](https://github.com/morluto/rea/blob/main/docs/client-verification.md)
  records platform/client combinations and remaining failures. Deterministic
  model fixtures are explicitly not evidence of live provider availability.
- [Releasing](https://github.com/morluto/rea/blob/main/docs/releasing.md) tests a
  retained package in a separate environment and publishes that artifact, then
  checks registry installation and upgrades. The
  [6.7.0 release](https://github.com/morluto/rea/releases/tag/rea-agents-6.7.0)
  even records that 6.6.0 was tagged but not published to npm: tags alone are
  insufficient delivery evidence.

These are inspected implementation/documentation mechanisms. Current workflow
run success was not established in this review. COAT can adopt the small-scale
version of these practices without adopting REA's domain or infrastructure size.

## Where COAT stands

| Area | Verified or inspectable now | Missing evidence or implementation |
| --- | --- | --- |
| Shared kernel | Three adapters use one lifecycle; a fourth test adapter checks extension; exact saved previews and recovery exist | Broader effects and independent adapter authors have not been demonstrated |
| Correctness | The prior verification records 81 Python and 5 Node tests, including real process exit, scope preservation and retries | These are local results; no CI or cross-platform continuous evidence exists |
| Main experience | Local browser text/fields journeys; synthetic audio output; explicit private/public boundaries | No independent remote two-person session, real microphone performance or native Audition playback validation |
| First use | Source checkout can run with Python and no third-party server runtime dependencies | No pyproject/build package, installed command or clean-machine installation check; web assets are source-tree-relative |
| Release and maintenance | MIT, protocol, architecture, contributor and verification documents | At inspection: no initial Git commit, remote, tags, CI, changelog or distributed release; a version constant is not a release |
| Deployment | Local server, expiring/revocable links and configurable public URL | Users must supply HTTPS networking; no tested deployment recipe, health/diagnostic command or documented maintenance path |
| Product clarity | Task, contribution, review and result are explicit | Source extraction and remote invitation setup still require technical effort; genericity is clearer in the API than in the user's first minute |

The evidence behind local results is in [verification.md](verification.md).
Tests were not rerun solely to count them in this review. They establish specific
behaviors, not native DAW compatibility, recording quality or product demand.

The technical primitives are familiar: scoped capabilities, typed results,
state transitions, adapters and durable publication. COAT's potential distinction
is the experience of inviting someone into a small piece of ongoing work and
bringing their contribution back with little coordination. That experience is
not yet sufficiently demonstrated. Adding more generic terminology will not
close that gap.

## Smallest credible public alpha

1. **Install the artifact.** Build a package with the web assets; install it in
   a clean environment outside the repository; start the CLI and complete one
   text task. Keep writable data outside the installed package. Test each OS
   that the release claims to support, especially the intended Audition host.
2. **Finish the signature journey.** Use two actual devices and HTTPS: invite
   from a saved Audition project, record a real performance in a browser, retry
   after an interruption, preview, then open and play the generated SESX.
   Record alignment, missing-media and routing results. This requires real
   hardware/software evidence, not another synthetic WAV fixture.
3. **Make the evidence repeatable.** CI runs the current Python, processor and
   three-domain checks plus installed-package and browser smoke checks. Add
   upgrade tests when an upgrade path exists. Do not imply all browser/device
   audio behavior can be certified in CI.
4. **Observe independent use.** Ask at least three independent collaborator
   pairs to complete tasks without developer coaching. Measure time to first
   submission, setup abandonment, misunderstandings and manual return steps;
   compare with their existing file-sharing workflow. This is an early gate,
   not proof of general market fit.
5. **Publish a bounded promise.** One short real demo, one install path, explicit
   supported versions, an alpha tag, release notes and issue/reporting routes.
   Show what works and link the remaining limits. Broader promotion should use
   this demonstrated journey rather than claim arbitrary-app collaboration.

## Design decision

> Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.

This is recorded in the root [AGENTS.md](../AGENTS.md) and
[CONTRIBUTING.md](../CONTRIBUTING.md). The current cleanup removes repeated
slogans, decorative labels and default diagnostic metadata, and reduces duplicate
review content. Essential form labels, access information, errors, output
locations and recovery remain part of the visible workflow. A further review of
the dedicated audio recorder and real phone use remains necessary.

## Checks after the design cleanup

JavaScript syntax passed. In local Chromium, a labeled Design QA contribution
changed the scene label to Garden entrance and passability to true. Original
values appeared only after editing; submission succeeded; owner review showed
one visible saved comparison, enabled acceptance only after preview, and ended
with applied. The resulting JSON file was read back and contained those two
values. At a 390 px viewport the form had no horizontal overflow and the
checkbox exposed one accessible field label. This was responsive emulation,
not a real phone test. The existing local preview process later stopped; after
restarting it, the persisted workspace and returned files remained available.

Screenshots are retained locally in ignored storage:
`.coat/browser-v2/design-cleanup.png` and
`.coat/browser-v2/design-fields-mobile.png`. This presentation-only change did
not rerun the prior full kernel suite or extend the native audio claims.
