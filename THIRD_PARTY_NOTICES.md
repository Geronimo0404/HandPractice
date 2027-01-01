# Third-party notices

HandPractice is an independently developed demonstration that adapts and combines the following upstream components. The upstream authors do not endorse this application. These components retain their own licenses; the main project's license does not override them.

| Component | Upstream | License / attribution | Location |
|---|---|---|---|
| Hand-thesia by V9011N | https://github.com/V9011N/pygame-piano-animator | MIT; © 2026 V9011N. Full text: licenses/Hand-thesia.txt | backend/engine (adapted for the local 3D pipeline, including geometry, MusicXML parsing, fingering and animation) |
| Google GNM Body | https://github.com/google/GNM ; https://github.com/google/GNM/blob/main/gnm/shape/README_BODY.md | Apache-2.0; full text including appended notices: licenses/GNM.txt | shared/rig.json: extracted and processed GNM hand mesh, skinning, skeletal rest data; modified for HandPractice |
| Three.js | https://github.com/mrdoob/three.js | MIT; licenses/three.txt | frontend/three.js |
| OpenSheetMusicDisplay | https://github.com/opensheetmusicdisplay/opensheetmusicdisplay | BSD-3-Clause; licenses/OSMD.txt and licenses/opensheetmusicdisplay.min.js.LICENSE.txt | frontend/opensheetmusicdisplay.min.js |
| SpessaSynth Core 4.4.16 | https://github.com/spessasus/spessasynth_core | Apache-2.0; licenses/SpessaSynth.txt and licenses/Audio.txt; bundled/minified for an uncompressed SF2 worker | frontend/spessa.js |
| fflate | https://github.com/101arrowz/fflate | MIT; licenses/fflate.txt | JS bundle |
| YDP Grand Piano (2016-08-04) | https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html | CC BY 3.0 — Zenph Studios / Dr. Mikhail Krishtal, OLPC and Roberto (FreePats). Bank redistributed unchanged, renamed YDP.sf2; licenses/YDP.txt and licenses/Audio.txt | Windows archive soundfonts/YDP.sf2 (not stored in the source repository) |
| CPython and NumPy | https://www.python.org/ ; https://numpy.org/ | Runtime redistributions retain the Python and NumPy license texts and bundled dependency notices under runtime/ | Windows archive only |

Optional Salamander piano is not part of this release. Private practice scores, third-party compositions, and screenshots of those scores are excluded. The only normal demo is the original A-minor technical exercise. Synthetic regression fixtures are maintained separately under tools/fixtures.

The archived upstream license texts are retained. Exact Hand-thesia/GNM upstream commit identifiers were not recorded in the delivered copy; do not invent them. Confirm their revisions and any additional required notices before a public release. No claim of clean-room reimplementation is made.
