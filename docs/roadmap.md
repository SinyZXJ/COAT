# Road to COAT 1.0

The release promise is that a project owner can invite someone into a specific
piece of work, review the contribution and open the result in their own
application. The first two workflows to qualify are Audition recording and
subtitle translation. Both use the same invitation, review and receipt system.

The 1.0 scope excludes trials with unfamiliar users, trials with external
extension developers, recording on a physical phone and reopening IDML in
Adobe InDesign. For IDML, the available desktop evidence is a Scribus import.
The [file return checks](research/file-returns.zh-CN.md) document the sample,
font substitution and observed output.

| Milestone | Acceptance criteria | Current evidence |
| --- | --- | --- |
| First collaboration | Start from a clean install, open a source, select the scope and share a guest link. Exercise a local draft, a submission receipt, owner review and a usable returned copy. Check the original file and the part outside the selection. | The [browser scenarios](verification.md#first-use-browser-regression) exercise recording and subtitle translation in separate owner and guest profiles. The [assisted cross-network SRT trial](verification.md#assisted-cross-network-subtitle-trial-2026-11-29) returned a cue from a phone to a Windows owner. |
| Reliable release | For each advertised platform, install the candidate artifact in a clean environment and complete a return. Upgrade with an open invitation and an accepted result. Exercise a disconnection, a lost response, an interrupted publication and a changed source. Check deduplication, recovery and the original files. | The [candidate checks](verification.md#release-candidate-checks) record a Windows wheel install and upgrade. The [network scenarios](verification.md#network-and-package-evaluation-2026-10-30) cover earlier builds. Record each platform and artifact at release. |
| Two qualified workflows | In Audition, reopen the returned session and check the original media, nonzero start, mono and stereo takes, routing and playback. For SRT and VTT, check the translation, timing and other cues in a named player. | An [Audition 2023 mono recording](verification.md#assisted-windows-recording-2026-11-29) and [mpv renders for both subtitle formats](verification.md#release-candidate-checks) are documented. A complete native stereo routing and playback check remains open. |
| Extensions | An installed extension appears in the owner workspace, accepts a valid browser submission, rejects an invalid result and returns a reviewed output without core changes. | An automated Windows loopback run installed COAT and the [brief extension](../examples/brief-extension) as separate packages. The owner selected the extension in the workspace. The guest API rejected a multiline title. A browser submitted a valid title, and the reviewed copy preserved all bytes outside it. |

## Release decision

Publish the supported versions and the evidence for each. Distinguish automated
checks from native-application results and assisted human use. Start with the
[framework overview](../README.md#how-it-works) for the collaboration
model and the [extension example](../README.md#build-your-own-workflow) for a runnable workflow.

The [workflow needs study](research/collaboration-needs.zh-CN.md) covers subtitle
proofreading and voice production. The [format expansion study](research/format-expansion.zh-CN.md)
ranks additional handoffs. The [20-format trial](research/format-trial.zh-CN.md)
documents the sample files and outcomes.
