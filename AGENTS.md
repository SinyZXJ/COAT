# COAT project instructions

## Design

> Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.

This principle applies to every product surface, example, screenshot and README.
Use grouping, proximity, alignment, typography and control placement to explain
relationships. Show the task and its primary action before implementation details.

- Remove decorative eyebrow labels, repeated slogans and redundant status text.
- Show each comparison or result once. Keep one clear primary action per state.
- Put protocol versions, IDs, hashes and diagnostic metadata in developer docs or
  an explicit details disclosure when they are useful.
- Keep real form labels, accessible names, focus indicators and announced errors.
  Do not replace accessible labels with placeholders or rely on color alone.
- Keep information that changes a decision: access scope, local-only links,
  recording constraints, source conflicts, output destinations and recovery.
- When an interaction needs repeated prose to explain it, improve its structure
  before adding another description. Document technical contracts precisely.

Review the affected rendered states after UI changes. Check narrow layouts when
changing layout; distinguish browser simulation from real device verification.

## Evidence

Keep implemented behavior, automated checks, native-application verification and
independent user validation separate. Do not describe passing synthetic fixtures
as proof of real recording quality or universal application support.
