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

The latest full Python suite contains 49 passing tests.

## Browser Validation

Browser checks have verified:

- Upload and demo pages load on port 5000.
- Lead, Harmony, and Raw track switching works.
- Raw 45/69/109 MIDI probe pitches render correctly.
- Raw range warnings remain disabled.
- 4/4, 3/4, and 6/8 controls render.
- Meter and BPM display in the stand.
- Full 4-beat 4/4 measures render with rests.
- Low-note gain levels differ from normal pitches.
- Metronome timing follows 0.5×, 1×, and 1.5× playback speed.
- Demo and upload pages render VexFlow notation.

## Current Remaining Work

The main remaining work is to improve real-world polyphonic lead extraction:

1. Test on representative songs, Rush E-style dense pieces, vocal songs,
   classical pieces, and simple monophonic recordings.
2. Compare the Lead track against Raw Polyphony and identify why the lead
   diverges at repeated or accompaniment-heavy sections.
3. Improve true source separation instead of relying only on band-pass filtering.
4. Add a dense-mix or hook-only extraction mode.
5. Improve score rendering for very dense and fast passages.
6. Replace in-memory sessions/jobs/cache with persistent storage.
7. Improve cache invalidation for profile and meter changes.
8. Add more real-song automated fixtures and visual regression checks.
9. Package run instructions and deployment configuration.
10. Reconfirm the measure-2-to-measure-5 runaway tie on a freshly re-uploaded
    audio file.
11. Add a per-BPM adaptive 3.5-second melodic duration clamp.
12. Standardize the final snap table in the engraver for whole, half, dotted,
    quarter, eighth, and sixteenth durations.

## Current Project State

The app is usable as a local prototype and can transcribe, process, engrave,
switch tracks, adjust saxophone range, add rests, display meters, and play
synthesized reference sound. It is not yet release-ready for highly accurate
real-world polyphonic melody extraction.
