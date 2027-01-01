# v0.7.1.4 Demo

First public demonstration candidate. Consolidates the 0.7.1.3 MIDI input implementation with the 0.7.1.4 sidebar changes, loading-dialog hotfix and localized action availability hotfix. No new fingering or motion solver was substituted.

- MIDI feedback uses separate colors for simulated left/right hands and real inputs; no correct/incorrect color grading.
- Curve/score list uses direct hover controls for pin, rename and remove.
- Single default A-minor exercise; no test scores in the standard UI. Compact loading dialog.
- Contact deviations invalidate adjacent interpolation intervals instead of hiding an entire held note. Actual invalid motion remains hidden and valid neighboring motion is preserved. Legacy failed tiles selectively regenerate.
- No third-party user scores or debug captures bundled in the Windows demo.

Checks: portable archive integrity, Python/JS syntax, real local HTTP/worker regression, MIDI matching regression, persistent catalog, cache invalidation and localized motion mask. Full Windows-specific GUI/hardware acceptance is not automatically certified; maintainer should test the final package on Windows before public posting.
