# HandPractice Demo architecture

HandPractice runs locally. The browser renders the score and 3D piano and handles Web MIDI; the Python service parses notation, plans fingering, calculates hand motion, and persists practice state. Only loopback HTTP is exposed.

| Layer | Directory / entry | Role |
|---|---|---|
| Application | server.py, start.cmd | Assemble local service and browser UI |
| Frontend | frontend/ | Sheet music, Three.js stage, transport, local sampled audio, MIDI feedback, practice controls |
| Backend | backend/ | MusicXML parser and performance timeline, fingering, GNM rig motion synthesis, jobs and caches, project records |
| Shared contract | shared/ | Local HTTP interface and derived GNM rig data |
| Development | tools/ | Regression tests and an independent fixture-based preview |
| Examples | examples/ | Only the A-minor demonstration |

The frontend uses `api.js` to call the local service. A single score clock synchronizes the notation, keyboard state, audio, and motion. Motion tiles contain global frame indices and per-hand pose rows. Failed contact samples invalidate adjacent interpolation intervals; otherwise valid neighboring motion remains available. Whole-hand failures and notes excluded before IK remain conservatively masked. Generation does not drive the audio clock.

The practice database is located under the user's local application data. It keeps score records, compatible reusable motion tiles, and practice settings. Saving an XMLHP produces a separate downloadable project; imported source files are not overwritten. Removing a curve from the catalog removes local practice records and caches only.

The browser sends real MIDI input to the practice matcher. The MIDI events affect physical key feedback and progression through expected attacks/holds, not the virtual hand's precomputed finger movements. Tempo controls currently scale playback, not motion replanning.
