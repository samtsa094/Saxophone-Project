# Saxophone Session Copilot - Complete Development History

## Project Summary

Saxophone Session Copilot is a Flask-based application that converts uploaded
audio or MIDI files into saxophone-oriented notation. The system uses
Spotify Basic Pitch for transcription, custom polyphonic cleanup and melody
selection, saxophone transposition and range processing, VexFlow engraving,
and browser Web Audio playback.

The intended workflow is:

1. Configure the saxophone type and player level.
2. Upload audio or MIDI.
3. Choose lead, harmony, or full-polyphony presentation.
4. Transpose the detected pitches for the selected saxophone.
5. Apply playable-range and rhythm processing.
6. Render a multi-line score.
7. Play a synthesized concert-pitch reference while following the score.

## Initial Application

The first implementation established the Flask structure and the core pages:

- Dashboard/profile page for instrument and playing-level settings.
- Upload page for audio submission.
- Prepared-session music stand.
- Obsidian/indigo responsive interface.
- Alto, Tenor, Soprano, and Baritone profile support.
- Beginner, Intermediate, and Advanced player levels.
- Optional Baritone Low A and Advanced Altissimo settings.

The initial stack uses Python, Flask, Jinja2, Semantic HTML, CSS, vanilla
JavaScript, VexFlow, and Web Audio.

## Audio and MIDI Support

The application was expanded to accept:

- MP3
- WAV
- M4A
- FLAC
- OGG
- AAC
- AIFF/AIF
- OPUS
- WMA
- MIDI/MIDI
- A 25 MB upload limit

MIDI uploads are read directly into note events. Audio uploads are decoded
through Basic Pitch. Invalid or corrupt decoders receive actionable errors
instead of silent failures.

## Spotify Basic Pitch Integration

Basic Pitch transcription was integrated through `utils/audio_processor.py`.
Its raw output was converted into structured note events with:

- MIDI pitch
- Start time
- Duration
- Velocity

Additional transcription work included:

- Frequency-bounded inference.
- Band-pass preprocessing for melodic ranges.
- Basic Pitch threshold configuration.
- Style presets for Classical and Pop/Rock material.
- BPM estimation and correction.
- Integer or half-BPM tempo normalization.
- Key-signature estimation.
- Correlation confidence gating for key signatures.
- Clear demo fallback behavior when optional transcription dependencies fail.

The music-detection pipeline now distinguishes MIDI from audio and reports the
transcription source and optional processing notice.

## Stem and Melody Processing

The original high/low band-pass filter remains as the lightweight fallback.
The system now also detects an installed Demucs package and attempts a
two-stem vocal/melody extraction with `htdemucs`.

The project includes a polyphonic note cleaner and lead/harmony extractor with:

- 35–40 ms onset clustering.
- 65–70 ms same-pitch micro-gap bridging.
- Sustained-pitch continuation.
- Velocity and duration filtering.
- Tessitura-aware candidate scoring.
- Pitch-distance and octave-leap penalties.
- Sticky candidate retention.
- A lead-outline cleanup pass that reduces isolated register splatter.
- Separate Lead Melody, Harmony Line, and Full Polyphony (Raw) track creation.

Full Polyphony (Raw) retains the raw detected note events while preserving
saxophone transposition.

## Saxophone Transposition

The `sax_engine` now applies horn-specific transposition:

- Soprano: +2 semitones
- Alto: +9 semitones
- Tenor: +14 semitones
- Baritone: +21 semitones

Range handling includes:

- Beginner and Intermediate upper limits.
- Advanced and Altissimo upper limits.
- Baritone Low A support.
- Phrase-level octave shifts.
- Isolated-note octave shifts.
- Octave adjustment metadata and range warnings.

Raw polyphony deliberately bypasses range enforcement. It keeps every detected
pitch and produces no range warnings, while Lead and Harmony tracks retain
normal saxophone range handling.

## Rhythm and Meter

Rhythm processing was improved from independent 16th-note snapping to cleaner
quantization:

- Lead and Harmony default to an 8th-note grid.
- Full Polyphony (Raw) retains 16th-note resolution.
- Note starts and durations are quantized rather than left as raw jitter.
- BPM is normalized to common integer or half-integer values.
- Histogram-style onset clustering reduces double-time and half-time mistakes.
- Standard dotted duration support was added.

Time-signature support includes:

- 4/4 with 16 sixteenth slots per measure.
- 3/4 with 12 sixteenth slots per measure.
- 6/8 with compound-meter geometry.

The upload form sends the selected meter through processing and the cache key.
The stand displays the active meter alongside BPM.

## VexFlow Notation

The vector engraver was expanded from a basic SVG staff into a multi-row
score renderer.

Implemented:

- Treble-clef score rendering.
- Multi-measure staff rows.
- Multi-line wrap for long pieces.
- 4-measure rows in normal desktop layouts.
- Rest insertion for empty time.
- Quarter, eighth, half, whole, and dotted rests.
- Key-signature rendering.
- Classical legato ties.
- Pop/Rock scoop and fall labels.
- Range-warning amber highlighting.
- Altissimo highlighting.
- SVG note identifiers and playback timestamps.
- Manual octave-toggle controls for range-adjusted lead/harmony notes.
- Raw-track removal of octave-toggle controls.
- Time signatures only on the first measure.
- Tie and slur boundaries that do not cross staff rows.
- 4-beat normalization for 4/4 measures.

## Digital Music Stand

The stand now includes:

- Lead, Harmony, and Full Polyphony track tabs.
- Play/pause transport.
- Playback speed selection.
- Metronome enablement.
- Synthesized concert-pitch playback.
- A moving timeline cursor.
- Current-note highlighting.
- Horizontal and vertical multi-row auto-scroll.
- Range-warning dialog and jump-to-note navigation.
- Processing details and detected-key summary.
- Responsive upload and score layouts.

Playback explicitly uses original concert pitches, while the score remains
written for the selected saxophone.

## Metronome and Low-Note Playback

The metronome was corrected to schedule from absolute beat boundaries rather
than restarting beat 0 on every tempo or resume change.

Verified playback intervals:

- 1×: 0.5 seconds per click at 120 BPM.
- 0.5×: 1.0 second per click at 120 BPM.
- 1.5×: approximately 0.333 seconds per click at 120 BPM.

Low synthesized notes receive pitch-compensated gain:

- MIDI 44: 0.80 peak gain.
- MIDI 48: approximately 0.65 peak gain.
- Gain tapers toward 0.12 by MIDI 62.
- MIDI 62 and above remain at the normal gain.

## Upload and Backend Reliability

The upload workflow now provides:

- Background worker execution.
- Task polling and progress stages.
- Session construction and redirect.
- MD5-based raw transcription caching.
- Meter-aware cache hashes.
- Cache eviction for long-running processes.
- Session and job eviction limits.
- JSON content-type guards.
- Friendly fallback messages for HTML/server failures.
- Supported-format validation and size limits.
- Clear corrupt-file and undecodable-file errors.

## UI Problems Resolved

Earlier UI issues addressed include:

- Shared port confusion at 5056 versus the working app on 5000.
- Preparing-session dialog appearing on the upload page before submission.
- Range-warning window behavior on raw polyphony.
- Repeated time signatures on every staff row.
- Diagonal cross-row tie/slur lines.
- Incorrect or incomplete 4-beat measure totals.
- Missing rests for empty beats and gaps.
- Metronome tempo drift.
- Low-note synthesized playback audibility.

## Melody Isolation Limitations and Improvements

Melody isolation remains an active improvement area because full polyphony
cannot be converted to a correct monophonic line without source context.

Implemented stabilization includes:

- Sticky active-voice retention.
- 12-semitone maximum lead-switch guard.
- Previous-pitch holding when no plausible candidate remains.
- Tessitura preference near MIDI 65.
- Same-pitch micro-gap merging.
- Sustained-source bonus.
- Octave-leap penalties.
- Local duration and velocity suppression.
- Lead outline smoothing.
- Maximum 2-second lead segment merging to prevent multi-measure runaway ties.
- Adjacent >12-semitone jump rejection.
- 76/81/61/59-style octave-splatter regression coverage.
- 7.875-second runaway-segment splitting coverage.
- Same-pitch fragments are not remerged after abnormal-duration splitting.

The aggressive Viterbi experiment was removed after it over-pruned real lead
lines and broke the expected test/active-session output.

## Runaway-Tie and Rhythm Accuracy Update

A v3.1 project guide was added to document the most recent root cause for
multi-measure tie chains:

- Basic Pitch decay/reverb tails can remain above frame thresholds after a
  musical release.
- `_append_segment()` can merge adjacent slices of the same source for far
  too long.
- Greedy duration chunking can convert a 5–8 second lead event into whole
  notes tied across several measures.

Current duration and contour fixes include:

- Lead source segments are not merged beyond 2 seconds.
- Abnormally long lead durations are split into bounded fragments.
- Extracted melody events are clamped to 2 seconds before boundary slicing.
- Monophonic sax-engine durations are additionally clamped to 1.5 measures.
- Split fragments are protected from re-merging.
- Adjacent lead pitches must not jump more than 12 semitones.
- Tessitura remains centered around MIDI 65.
- Sustained bass and overtone candidates receive lower effective preference.

The observed 81-pitch segment that sustained across measures 2–5 is addressed
through both extraction-level and sax-engine-level duration clamping. The fix
is pending reconfirmation on the newest fresh upload; existing sessions retain
data generated before server changes and must be re-uploaded. Recent browser
results show that lead selection can still be musically incorrect even after
the runaway-duration fix, so this area remains under active development.

## Test Coverage

The project has automated tests for:

- Profile and instrument settings.
- Upload formats and invalid submissions.
- Background processing.
- Raw transcription cache reuse.
- Lead/harmony/raw track construction.
- MIDI and audio reading.
- BPM estimation.
- Key-signature estimation.
- Saxophone transposition.
- Range flags and isolated octave shifts.
- 8th- and 16th-grid quantization.
- Raw range-bypass behavior.
- Stem fallback behavior.
- Ghost-note rejection.
- Same-pitch gap bridging.
- Onset clustering.
- Lead contour and octave-jump protection.
- 3/4 phrase grouping.
- Adjacent >12-semitone lead-jump protection.
- Abnormal 7.875-second lead-duration splitting.
- Bass and overtone continuity cases.
- Split-fragment non-remerging.
- Producer-level 2-second event clamping.
- Monophonic 1.5-measure duration clamping.
- Cross-measure tie suppression.

## Melody Isolation, Engraving, and Stand UI Upgrade

Major algorithmic, engraving, persistence, and UI upgrades were subsequently implemented and verified across the pipeline:

- **Stereo Center-Focus & Harmonic Pre-Filtering (`utils/stem_separator.py`)**:
  Added stereo mid/side center-focus spectral masking (`>= 2048` samples when left and right channels differ) paired with `librosa.effects.harmonic()` isolation (`>= 4096` samples) alongside the 150–3500 Hz band-pass filter so centered lead lines stand out above wide-panned accompaniment and percussive transients.
- **Weighted Transcription, Presets, & BPM Clustering (`utils/audio_processor.py`, `config.py`)**:
  Switched audio inference to use Basic Pitch `model_output_to_notes()` with frequency-dependent onset weighting, added `sensitivity` presets (`simple`, `balanced`, `dense`) plus the `Studio` genre preset, moved threshold defaults in `config.py` to `None` when unset by env vars so presets take effect, added `_filter_raw_audio_artifacts()`, and upgraded `estimate_bpm()` with onset clustering, chord-jitter filtering, tempo folding before rounding, and 65–175 BPM grid-alignment scoring.
- **Viterbi Lead Tracker, Fast Runs, Repeated Notes, & Ostinato Suppression (`utils/voice_extractor.py`)**:
  Replaced the earlier greedy left-to-right tracker with time-weighted Viterbi dynamic programming (`_viterbi_lead_path`) plus `_filter_harmonic_overtones`, repeated-note preservation (e.g., *Jingle Bells*), unconstrained fast high-register skyline tracking (`0.040` window and `90`/`98` ceiling for *Rush E*-style passages), `bpm`-scaled clustering/durations, `_mark_ostinato_accompaniment` for repeating low accompaniment beneath melodies, and `_assign_local_register_anchors`.
- **Global Octave Pre-Alignment (`utils/sax_engine.py`)**:
  Added song-level global octave pre-alignment when more than 30% of transposed pitches fall outside the selected horn's range, plus explicit `global_octave_shift` overrides.
- **Cross-Measure Slurs, Beaming, Key Accidentals, & Smooth Cursor (`static/js/engraver.js`, `static/js/audio_stand.js`)**:
  Fixed slow-tempo (`> 2.0s`) note dropping; enabled cross-measure ties (`StaveTie`), cross-measure `Classical` phrase slurs (`Vex.Flow.Curve`), and cross-row outgoing/incoming half-ties; added key-signature-aware note spelling with per-measure accidental tracking (`Accidental`), automatic meter-grouped beaming (`Beam.generateBeams`), measure numbers (`stave.setMeasure`), clickable seek/octave note activation, and smooth GPU `translate3d` cursor gliding through `rowEndX` with instant horizontal snap on row wraps.
- **Session Persistence, Live Adjustments, & Upgraded Stand UI (`app.py`, `templates/*.html`)**:
  Added JSON disk-backed session persistence under `<UPLOAD_FOLDER>/sessions`, recent sessions navigation in the sidebar and dashboard, drag-and-drop audio upload (`#drop-zone`), `sensitivity` selector (`simple`, `balanced`, `dense`) included in cache keys, `POST /session/<session_id>/adjust` for live BPM/Tap Tempo, meter (`4/4`, `3/4`, `6/8`), whole-song `-1 Oct` / `+1 Oct` and per-phrase octave shifts, playback seek scrubber, A–B measure range looping, distinct active nav/tab styling, and a `@media print` sheet-music stylesheet.

The latest full Python suite contains 75 passing tests (`unittest` across `test_app`, `test_audio_processor`, `test_sax_engine`, `test_stem_separator`, and `test_voice_extractor`).

## Browser Validation

Browser checks have verified:

- Upload and demo pages load on port 5000 and local verification server port 5055 with zero console errors or failed HTTP requests.
- Active sidebar navigation highlights (`aria-current="page"`) update between Dashboard and Upload, and active voice-switcher tabs (`aria-selected="true"`) visually distinguish Lead Melody, Harmony Line, and Full Polyphony (Raw).
- Drag-and-drop upload (`#drop-zone`) and `sensitivity` (`simple` / `balanced` / `dense`) submit and redirect cleanly to `/session/<id>`.
- VexFlow renders measures, clefs, key signatures, beams (`.vf-beam`), measure numbers, cross-measure slurs/ties, and key-aware accidentals across `4/4`, `3/4`, and `6/8`.
- Playback scrubber (`#playback-seek`), clickable cursor positioning (`#timeline-cursor`), note click-mode toggling, A–B bar looping controls, live meter switching (`3/4`), and global `-1 Oct` adjustment via `POST /session/<id>/adjust` update the DOM and re-render SVG notation cleanly.
- Raw 45/69/109 MIDI probe pitches, low-note gain scaling, and metronome speed scaling (`0.5×`, `1×`, `1.5×`) function as expected.

## Current Remaining Work

Remaining work focuses on production hardening and broader real-song evaluation:

1. Expand automated regression fixtures using real audio excerpts across pop vocals, classical solos, dense piano (*Rush E*), and repeated-note melodies (*Jingle Bells*).
2. Evaluate optional heavyweight neural stem separation (e.g., Demucs/BS-RoFormer) for dense studio mixes where mid/side + harmonic pre-filtering leaves heavy centered accompaniment.
3. Package production WSGI configuration, health checks, and deployment documentation.

## Current Project State

The application provides an interactive digital music stand with disk-persisted sessions, sensitivity-configurable polyphonic melody isolation, Viterbi skyline tracking, automatic beaming, key-signature accidentals, cross-measure ties/slurs, smooth GPU cursor playback, A–B measure looping, Tap Tempo/BPM/meter/octave live re-engraving, and print-ready sheet music, backed by 75 passing unit tests and end-to-end headless browser verification.
