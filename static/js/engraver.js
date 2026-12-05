(function () {
  const SHARP_SPELLING = [
    ["c", ""],
    ["c", "#"],
    ["d", ""],
    ["d", "#"],
    ["e", ""],
    ["f", ""],
    ["f", "#"],
    ["g", ""],
    ["g", "#"],
    ["a", ""],
    ["a", "#"],
    ["b", ""],
  ];
  const FLAT_SPELLING = [
    ["c", ""],
    ["d", "b"],
    ["d", ""],
    ["e", "b"],
    ["e", ""],
    ["f", ""],
    ["g", "b"],
    ["g", ""],
    ["a", "b"],
    ["a", ""],
    ["b", "b"],
    ["b", ""],
  ];
  const KEY_SIGNATURE_ACCIDENTALS = {
    C: {},
    Am: {},
    G: { f: "#" },
    Em: { f: "#" },
    D: { f: "#", c: "#" },
    Bm: { f: "#", c: "#" },
    A: { f: "#", c: "#", g: "#" },
    "F#m": { f: "#", c: "#", g: "#" },
    E: { f: "#", c: "#", g: "#", d: "#" },
    "C#m": { f: "#", c: "#", g: "#", d: "#" },
    B: { f: "#", c: "#", g: "#", d: "#", a: "#" },
    "G#m": { f: "#", c: "#", g: "#", d: "#", a: "#" },
    "F#": { f: "#", c: "#", g: "#", d: "#", a: "#", e: "#" },
    "D#m": { f: "#", c: "#", g: "#", d: "#", a: "#", e: "#" },
    F: { b: "b" },
    Dm: { b: "b" },
    Bb: { b: "b", e: "b" },
    Gm: { b: "b", e: "b" },
    Eb: { b: "b", e: "b", a: "b" },
    Cm: { b: "b", e: "b", a: "b" },
    Ab: { b: "b", e: "b", a: "b", d: "b" },
    Fm: { b: "b", e: "b", a: "b", d: "b" },
    Db: { b: "b", e: "b", a: "b", d: "b", g: "b" },
    Bbm: { b: "b", e: "b", a: "b", d: "b", g: "b" },
    Gb: { b: "b", e: "b", a: "b", d: "b", g: "b", c: "b" },
    Ebm: { b: "b", e: "b", a: "b", d: "b", g: "b", c: "b" },
  };
  const FLAT_KEY_NAMES = new Set([
    "F", "Dm", "Bb", "Gm", "Eb", "Cm", "Ab", "Fm", "Db", "Bbm", "Gb", "Ebm",
  ]);

  function spellMidiPitch(midiPitch, keySignature) {
    const pitchClass = ((midiPitch % 12) + 12) % 12;
    const octave = Math.floor(midiPitch / 12) - 1;
    const table = FLAT_KEY_NAMES.has(keySignature) ? FLAT_SPELLING : SHARP_SPELLING;
    const [letter, acc] = table[pitchClass];
    return {
      key: `${letter}${acc}/${octave}`,
      letter,
      accidental: acc,
      octave,
      slotKey: `${letter}/${octave}`,
    };
  }

  function midiToVexKey(midiPitch, keySignature = "C") {
    return spellMidiPitch(midiPitch, keySignature).key;
  }

  const DURATION_SLOTS = [
    { slots: 16, vex: "w" },
    { slots: 12, vex: "h", dotted: true },
    { slots: 8, vex: "h" },
    { slots: 6, vex: "q", dotted: true },
    { slots: 4, vex: "q" },
    { slots: 3, vex: "8", dotted: true },
    { slots: 2, vex: "8" },
    { slots: 1, vex: "16" },
  ];
  function defineMeter(beatsPerMeasure, beatUnitDenominator, accentBeats) {
    const beatUnitSlots = 16 / beatUnitDenominator;
    return {
      measureSlots: beatsPerMeasure * beatUnitSlots,
      beatsPerMeasure,
      beatUnitDenominator,
      accentBeats,
      voiceTime: {
        num_beats: beatsPerMeasure,
        beat_value: beatUnitDenominator,
      },
    };
  }
  const METER_CONFIGS = {
    "4/4": defineMeter(4, 4, [0]),
    "3/4": defineMeter(3, 4, [0]),
    "6/8": defineMeter(6, 8, [0, 3]),
  };
  const MEASURE_SLOTS = 16;
  const MEASURE_WIDTH = 260;
  const MEASURES_PER_LINE = 4;
  const ROW_HEIGHT = 160;

  function appendRestSlots(entries, startSlot, slots, measureSlots = MEASURE_SLOTS) {
    let remaining = slots;
    let cursor = startSlot;
    while (remaining > 0) {
      const measureRemaining = measureSlots - (cursor % measureSlots);
      const available = Math.min(remaining, measureRemaining);
      let chunkRemaining = available;
      for (const duration of DURATION_SLOTS) {
        while (chunkRemaining >= duration.slots) {
          entries.push({
            kind: "rest",
            startSlot: cursor,
            slots: duration.slots,
            vexDuration: `${duration.vex}r`,
            dotted: Boolean(duration.dotted),
          });
          cursor += duration.slots;
          chunkRemaining -= duration.slots;
          remaining -= duration.slots;
        }
      }
    }
    return cursor;
  }

  function appendEntrySlots(entries, entry, startSlot, slots) {
    let remaining = slots;
    let cursor = startSlot;
    for (const duration of DURATION_SLOTS) {
      while (remaining >= duration.slots) {
        entries.push({
          ...entry,
          startSlot: cursor,
          slots: duration.slots,
          vexDuration: `${duration.vex}${entry.kind === "rest" ? "r" : ""}`,
          dotted: Boolean(duration.dotted),
        });
        cursor += duration.slots;
        remaining -= duration.slots;
      }
    }
    if (remaining !== 0) {
      throw new Error(`Could not encode ${remaining} duration slots.`);
    }
    return cursor;
  }

  function normalizeMeasureEntries(entries, measureCount, measureSlots = MEASURE_SLOTS) {
    const normalized = [];
    for (let measureIndex = 0; measureIndex < measureCount; measureIndex += 1) {
      const measureStart = measureIndex * measureSlots;
      const measureEnd = measureStart + measureSlots;
      const normalizedStart = normalized.length;
      let cursor = measureStart;
      const measureEntries = entries
        .filter((entry) => (
          entry.startSlot < measureEnd
          && entry.startSlot + entry.slots > measureStart
        ))
        .sort((left, right) => left.startSlot - right.startSlot);

      for (const entry of measureEntries) {
        const entryStart = Math.max(measureStart, entry.startSlot);
        const entryEnd = Math.min(measureEnd, entry.startSlot + entry.slots);
        if (entryEnd <= cursor) {
          continue;
        }
        if (entryStart > cursor) {
          cursor = appendRestSlots(normalized, cursor, entryStart - cursor, measureSlots);
        }

        const available = entryEnd - cursor;
        if (available <= 0) {
          continue;
        }
        cursor = appendEntrySlots(normalized, entry, cursor, available);
      }

      if (cursor < measureEnd) {
        cursor = appendRestSlots(normalized, cursor, measureEnd - cursor, measureSlots);
      }

      const normalizedMeasureEntries = normalized.slice(normalizedStart);
      const filledSlots = normalizedMeasureEntries.reduce(
        (total, entry) => total + entry.slots,
        0
      );
      const engravedSlots = normalizedMeasureEntries.reduce((total, entry) => {
        const durationCode = entry.vexDuration.replace(/r$/, "");
        const duration = DURATION_SLOTS.find((candidate) => (
          candidate.vex === durationCode
          && Boolean(candidate.dotted) === Boolean(entry.dotted)
        ));
        if (!duration || duration.slots !== entry.slots) {
          throw new Error(
            `Invalid engraved duration in measure ${measureIndex + 1}.`
          );
        }
        return total + duration.slots;
      }, 0);
      if (filledSlots !== measureSlots || engravedSlots !== measureSlots) {
        throw new Error(
          `Measure ${measureIndex + 1} engraves ${engravedSlots} of ${measureSlots} sixteenth-note slots.`
        );
      }
    }
    return normalized;
  }

  function makeTimeline(scoreData) {
    const bpm = scoreData.bpm || 120;
    const beatSeconds = 60 / bpm;
    const meter = METER_CONFIGS[scoreData.time_signature] || METER_CONFIGS["4/4"];
    const measureSlots = meter.measureSlots;
    const sourceNotes = [...(scoreData.processed_notes || [])]
      .filter((note) => Number(note.duration) > 0)
      .sort(
        (left, right) => left.start - right.start || right.velocity - left.velocity
      );
    const strongestByOnset = new Map();
    for (const note of sourceNotes) {
      const onsetSlot = Math.max(0, Math.round(note.start / beatSeconds * 4));
      const current = strongestByOnset.get(onsetSlot);
      if (!current || note.velocity > current.note.velocity) {
        strongestByOnset.set(onsetSlot, { note, onsetSlot });
      }
    }

    const entries = [];
    let cursor = 0;
    for (const { note, onsetSlot } of strongestByOnset.values()) {
      if (onsetSlot < cursor) {
        continue;
      }
      if (onsetSlot > cursor) {
        cursor = appendRestSlots(entries, cursor, onsetSlot - cursor, measureSlots);
      }

      let remaining = Math.max(
        1,
        Math.round(note.duration / beatSeconds * 4)
      );
      remaining = Math.min(remaining, measureSlots);
      let noteCursor = cursor;
      while (remaining > 0) {
        const measureRemaining = measureSlots - (noteCursor % measureSlots);
        const available = Math.min(remaining, measureRemaining);
        let chunkRemaining = available;
        for (const duration of DURATION_SLOTS) {
          while (chunkRemaining >= duration.slots) {
            entries.push({
              kind: "note",
              event: note,
              startSlot: noteCursor,
              slots: duration.slots,
              vexDuration: duration.vex,
              dotted: Boolean(duration.dotted),
            });
            noteCursor += duration.slots;
            chunkRemaining -= duration.slots;
            remaining -= duration.slots;
          }
        }
      }
      cursor = noteCursor;
    }

    const measureCount = Math.max(1, Math.ceil(cursor / measureSlots));
    const endSlot = measureCount * measureSlots;
    if (cursor < endSlot) {
      cursor = appendRestSlots(entries, cursor, endSlot - cursor, measureSlots);
    }
    const normalizedEntries = normalizeMeasureEntries(entries, measureCount, measureSlots);
    return {
      entries: normalizedEntries,
      measureCount,
      bpm: bpm,
      beatSeconds,
      beatUnitSeconds: beatSeconds * 4 / meter.beatUnitDenominator,
    };
  }

  function makePolyphonicTimeline(scoreData) {
    const bpm = scoreData.bpm || 120;
    const beatSeconds = 60 / bpm;
    const meter = METER_CONFIGS[scoreData.time_signature] || METER_CONFIGS["4/4"];
    const measureSlots = meter.measureSlots;
    const sourceNotes = [...(scoreData.processed_notes || [])].sort(
      (left, right) => left.start - right.start || right.velocity - left.velocity
    );
    const groups = new Map();
    for (const note of sourceNotes) {
      const onsetSlot = Math.max(0, Math.round(note.start / beatSeconds * 4));
      if (!groups.has(onsetSlot)) {
        groups.set(onsetSlot, []);
      }
      groups.get(onsetSlot).push(note);
    }

    const onsets = [...groups.keys()].sort((left, right) => left - right);
    const entries = [];
    let cursor = 0;
    for (let index = 0; index < onsets.length; index += 1) {
      const onsetSlot = onsets[index];
      if (onsetSlot > cursor) {
        cursor = appendRestSlots(entries, cursor, onsetSlot - cursor, measureSlots);
      }
      const notes = groups.get(onsetSlot);
      notes.sort((left, right) => left.pitch - right.pitch);
      const nextOnset = onsets[index + 1];
      const longestDuration = Math.max(
        1,
        ...notes.map((note) => Math.round(note.duration / beatSeconds * 4))
      );
      const durationSlots = nextOnset === undefined
        ? longestDuration
        : Math.max(1, Math.min(longestDuration, nextOnset - onsetSlot));
      let noteCursor = onsetSlot;
      let remaining = durationSlots;
      while (remaining > 0) {
        const measureRemaining = measureSlots - (noteCursor % measureSlots);
        const available = Math.min(remaining, measureRemaining);
        let chunkRemaining = available;
        for (const duration of DURATION_SLOTS) {
          while (chunkRemaining >= duration.slots) {
            entries.push({
              kind: "note",
              events: notes,
              startSlot: noteCursor,
              slots: duration.slots,
              vexDuration: duration.vex,
              dotted: Boolean(duration.dotted),
            });
            noteCursor += duration.slots;
            chunkRemaining -= duration.slots;
            remaining -= duration.slots;
          }
        }
      }
      cursor = Math.max(cursor, onsetSlot + durationSlots);
    }

    const measureCount = Math.max(1, Math.ceil(cursor / measureSlots));
    const endSlot = measureCount * measureSlots;
    if (cursor < endSlot) {
      cursor = appendRestSlots(entries, cursor, endSlot - cursor, measureSlots);
    }
    const normalizedEntries = normalizeMeasureEntries(entries, measureCount, measureSlots);
    return {
      entries: normalizedEntries,
      measureCount,
      bpm,
      beatSeconds,
      beatUnitSeconds: beatSeconds * 4 / meter.beatUnitDenominator,
    };
  }

  function renderSaxophoneScore(scoreData, genreStyle) {
    const container = document.getElementById("notation-canvas");
    const viewport = document.getElementById("score-viewport");
    const cursorElement = document.getElementById("timeline-cursor");
    container.replaceChildren(cursorElement);

    if (!window.Vex || !window.Vex.Flow) {
      container.appendChild(document.createTextNode(
        "Notation library could not be loaded. Check your internet connection and reload."
      ));
      throw new Error("VexFlow is unavailable.");
    }

    const timeline = scoreData.selected_track === "all_voices"
      ? makePolyphonicTimeline(scoreData)
      : makeTimeline(scoreData);
    const timeSignature = scoreData.time_signature || "4/4";
    const measureSlots = (METER_CONFIGS[timeSignature] || METER_CONFIGS["4/4"]).measureSlots;
    const lineCount = Math.ceil(timeline.measureCount / MEASURES_PER_LINE);
    const width =
      16 + Math.min(timeline.measureCount, MEASURES_PER_LINE) * MEASURE_WIDTH;
    const height = 190 + (lineCount - 1) * ROW_HEIGHT;
    container.style.width = `${width}px`;
    container.style.minWidth = `${width}px`;

    const {
      Renderer,
      Stave,
      Voice,
      Formatter,
      StaveNote,
      StaveTie,
      Curve,
      Dot,
      Accidental,
      Beam,
      Fraction,
    } = window.Vex.Flow;
    const keySignature = scoreData.key_signature || "C";
    const keyDefaults = KEY_SIGNATURE_ACCIDENTALS[keySignature] || {};
    const allowRangeWarnings = scoreData.selected_track !== "all_voices";
    const renderer = new Renderer(container, Renderer.Backends.SVG);
    renderer.resize(width, height);
    const context = renderer.getContext();
    const notesByEvent = new Map();
    const segmentsByEvent = new Map();
    const noteAnchors = [];
    const cursorAnchors = [];
    const measureStartTimes = [];
    const rowEndXByRowTop = new Map();
    const sixteenthSeconds = timeline.beatSeconds / 4;

    for (let measureIndex = 0; measureIndex < timeline.measureCount; measureIndex += 1) {
      const measureStart = measureIndex * measureSlots;
      const measureEnd = measureStart + measureSlots;
      measureStartTimes.push({
        measure: measureIndex + 1,
        start: measureStart * sixteenthSeconds,
        end: measureEnd * sixteenthSeconds,
      });
      const measureInLine = measureIndex % MEASURES_PER_LINE;
      const rowIndex = Math.floor(measureIndex / MEASURES_PER_LINE);
      const staveY = 35 + rowIndex * ROW_HEIGHT;
      const rowTop = staveY - 11;
      const stave = new Stave(
        8 + measureInLine * MEASURE_WIDTH,
        staveY,
        MEASURE_WIDTH
      );
      rowEndXByRowTop.set(rowTop, stave.getX() + stave.getWidth() - 4);
      if (typeof stave.setMeasure === "function") {
        stave.setMeasure(measureIndex + 1);
      }
      if (measureInLine === 0) {
        stave.addClef("treble");
        if (measureIndex === 0) {
          stave.addTimeSignature(timeSignature);
        }
        if (scoreData.key_signature) {
          stave.addKeySignature(scoreData.key_signature);
        }
      }
      stave.setContext(context).draw();

      const measureEntries = timeline.entries.filter(
        (entry) => entry.startSlot >= measureStart && entry.startSlot < measureEnd
      );
      const voice = new Voice(
        (METER_CONFIGS[timeSignature] || METER_CONFIGS["4/4"]).voiceTime
      );
      voice.setMode(Voice.Mode.SOFT);
      const entryNotes = [];
      const measureAccidentals = new Map();

      for (const entry of measureEntries) {
        const events = entry.events || [entry.event];
        const vexDuration = entry.dotted
          ? `${entry.vexDuration.replace(/r$/, "")}d${entry.kind === "rest" ? "r" : ""}`
          : entry.vexDuration;
        const spelledEvents = entry.kind === "note"
          ? events.map((event) => spellMidiPitch(event.pitch, keySignature))
          : [];
        const vexNote = entry.kind === "rest"
          ? new StaveNote({
            keys: ["b/4"],
            duration: vexDuration,
            clef: "treble",
            type: "r",
          })
          : new StaveNote({
            keys: spelledEvents.map((spelled) => spelled.key),
            duration: vexDuration,
            clef: "treble",
          });
        if (entry.kind === "note" && typeof Accidental === "function") {
          spelledEvents.forEach((spelled, keyIndex) => {
            const currentAcc = measureAccidentals.has(spelled.slotKey)
              ? measureAccidentals.get(spelled.slotKey)
              : (keyDefaults[spelled.letter] || "");
            if (spelled.accidental !== currentAcc) {
              const symbol = spelled.accidental || "n";
              vexNote.addModifier(new Accidental(symbol), keyIndex);
              measureAccidentals.set(spelled.slotKey, spelled.accidental);
            }
          });
        }
        if (entry.dotted) {
          if (typeof Dot.buildAndAttach !== "function") {
            throw new Error("VexFlow cannot render dotted note durations.");
          }
          Dot.buildAndAttach([vexNote], { all: true });
        }
        if (
          entry.kind === "note"
          && events.some((event) => event.shifted_up || event.shifted_down)
        ) {
          vexNote.setStyle({ fillStyle: "#F59E0B", strokeStyle: "#F59E0B" });
        }
        voice.addTickable(vexNote);
        entryNotes.push({ entry, vexNote });
      }

      const usedTicks = voice.getTicksUsed().value();
      const measureTicks = voice.getTotalTicks().value();
      if (usedTicks !== measureTicks) {
        throw new Error(
          `Measure ${measureIndex + 1} contains ${usedTicks} of ${measureTicks} VexFlow ticks.`
        );
      }

      let beams = [];
      if (
        typeof Beam === "function"
        && typeof Beam.generateBeams === "function"
        && typeof Fraction === "function"
      ) {
        const beamGroups = timeSignature === "6/8"
          ? [new Fraction(3, 8)]
          : [new Fraction(2, 8)];
        beams = Beam.generateBeams(
          entryNotes.map((item) => item.vexNote),
          { groups: beamGroups }
        );
      }

      new Formatter().joinVoices([voice]).formatToStave([voice], stave);
      voice.draw(context, stave);
      beams.forEach((beam) => beam.setContext(context).draw());

      for (const { entry, vexNote } of entryNotes) {
        cursorAnchors.push({
          start: entry.startSlot * sixteenthSeconds,
          end: (entry.startSlot + entry.slots) * sixteenthSeconds,
          x: vexNote.getAbsoluteX(),
          rowTop,
          measureIndex,
        });
        if (entry.kind !== "note") {
          continue;
        }
        const svgElement = vexNote.getSVGElement();
        const events = entry.events || [entry.event];
        events.forEach((scoreEvent, eventIndex) => {
          const ref = {
            id: scoreEvent.id,
            pitch: scoreEvent.pitch,
            playbackPitch: typeof scoreEvent.playbackPitch === "number"
              ? scoreEvent.playbackPitch
              : (typeof scoreEvent.original_pitch === "number"
                ? scoreEvent.original_pitch
                : scoreEvent.pitch),
            start: scoreEvent.start,
            duration: scoreEvent.duration,
            segmentStart: entry.startSlot * sixteenthSeconds,
            segmentDuration: entry.slots * sixteenthSeconds,
            startSlot: entry.startSlot,
            slots: entry.slots,
            slurToNext: Boolean(scoreEvent.slur_to_next),
            slurId: scoreEvent.slur_id ?? null,
            x: vexNote.getAbsoluteX(),
            rowTop,
            measureIndex,
            element: svgElement,
            note: vexNote,
            chordIndex: eventIndex,
            shifted: scoreEvent.shifted_up || scoreEvent.shifted_down,
            altissimo: scoreEvent.pitch > 91,
          };
          if (allowRangeWarnings && ref.shifted && svgElement) {
            svgElement.classList.add("score-warning-note");
          } else if (allowRangeWarnings && ref.altissimo && svgElement) {
            svgElement.classList.add("score-altissimo-note");
          }
          if (svgElement && eventIndex === 0) {
            const handleNoteActivate = (event) => {
              const mode = window.scoreInteractionMode || "seek";
              const wantsOctave = (
                allowRangeWarnings
                && (mode === "octave" || (event && event.shiftKey))
              );
              if (wantsOctave) {
                window.toggleNoteOctave(scoreEvent.id);
              } else if (typeof window.seekPlaybackTo === "function") {
                window.seekPlaybackTo(scoreEvent.start);
              } else if (allowRangeWarnings) {
                window.toggleNoteOctave(scoreEvent.id);
              }
            };
            svgElement.setAttribute("tabindex", "0");
            svgElement.setAttribute("role", "button");
            svgElement.setAttribute(
              "aria-label",
              allowRangeWarnings
                ? `MIDI pitch ${scoreEvent.pitch}; click to seek or toggle octave`
                : `MIDI pitch ${scoreEvent.pitch}; click to seek playback`
            );
            svgElement.style.cursor = "pointer";
            svgElement.addEventListener("click", handleNoteActivate);
            svgElement.addEventListener("keydown", (event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                handleNoteActivate(event);
              }
            });
          }
          if (!segmentsByEvent.has(scoreEvent.id)) {
            segmentsByEvent.set(scoreEvent.id, []);
          }
          segmentsByEvent.get(scoreEvent.id).push(ref);
          if (!notesByEvent.has(scoreEvent.id)) {
            notesByEvent.set(scoreEvent.id, ref);
            noteAnchors.push(ref);
          }
        });
      }
    }

    function drawSegmentTie(firstSeg, lastSeg) {
      if (!firstSeg || !lastSeg) {
        return;
      }
      if (firstSeg.rowTop === lastSeg.rowTop) {
        new StaveTie({
          first_note: firstSeg.note,
          last_note: lastSeg.note,
          first_indices: [firstSeg.chordIndex],
          last_indices: [lastSeg.chordIndex],
        }).setContext(context).draw();
        return;
      }
      new StaveTie({
        first_note: firstSeg.note,
        last_note: null,
        first_indices: [firstSeg.chordIndex],
        last_indices: [firstSeg.chordIndex],
      }).setContext(context).draw();
      new StaveTie({
        first_note: null,
        last_note: lastSeg.note,
        first_indices: [lastSeg.chordIndex],
        last_indices: [lastSeg.chordIndex],
      }).setContext(context).draw();
    }

    function drawPhraseSlur(firstSeg, lastSeg) {
      if (!firstSeg || !lastSeg || firstSeg.note === lastSeg.note) {
        return;
      }
      if (firstSeg.rowTop !== lastSeg.rowTop) {
        drawSegmentTie(firstSeg, lastSeg);
        return;
      }
      if (typeof Curve === "function") {
        const position = Curve.Position ? Curve.Position.NEAR_HEAD : 1;
        new Curve(firstSeg.note, lastSeg.note, {
          cps: [
            { x: 0, y: 12 },
            { x: 0, y: 12 },
          ],
          position,
        }).setContext(context).draw();
        return;
      }
      drawSegmentTie(firstSeg, lastSeg);
    }

    function areContiguousNotes(previous, current) {
      const prevSegments = segmentsByEvent.get(previous.id) || [previous];
      const currSegments = segmentsByEvent.get(current.id) || [current];
      const prevTail = prevSegments[prevSegments.length - 1];
      const currHead = currSegments[0];
      if (!prevTail || !currHead) {
        return false;
      }
      if (
        typeof prevTail.startSlot === "number"
        && typeof prevTail.slots === "number"
        && typeof currHead.startSlot === "number"
      ) {
        return prevTail.startSlot + prevTail.slots === currHead.startSlot;
      }
      return Math.abs(previous.start + previous.duration - current.start) < 0.001;
    }

    for (const segments of segmentsByEvent.values()) {
      segments.sort((left, right) => (
        left.measureIndex - right.measureIndex
        || (left.startSlot ?? 0) - (right.startSlot ?? 0)
        || left.x - right.x
      ));
      for (let index = 1; index < segments.length; index += 1) {
        drawSegmentTie(segments[index - 1], segments[index]);
      }
    }

    noteAnchors.sort((left, right) => (
      left.start - right.start
      || left.measureIndex - right.measureIndex
      || left.x - right.x
    ));

    if (genreStyle === "Classical") {
      let slurStartSeg = null;
      let slurPrevSeg = null;
      let slurCount = 0;

      const flushSlur = () => {
        if (slurStartSeg && slurPrevSeg && slurStartSeg !== slurPrevSeg) {
          drawPhraseSlur(slurStartSeg, slurPrevSeg);
        }
        slurStartSeg = null;
        slurPrevSeg = null;
        slurCount = 0;
      };

      for (let index = 1; index < noteAnchors.length; index += 1) {
        const previous = noteAnchors[index - 1];
        const current = noteAnchors[index];
        const prevSegments = segmentsByEvent.get(previous.id) || [previous];
        const currSegments = segmentsByEvent.get(current.id) || [current];
        const prevTail = prevSegments[prevSegments.length - 1];
        const currHead = currSegments[0];
        const contiguous = areContiguousNotes(previous, current);

        if (!contiguous) {
          flushSlur();
          continue;
        }

        if (previous.pitch === current.pitch) {
          flushSlur();
          drawSegmentTie(prevTail, currHead);
          continue;
        }

        if (prevTail.rowTop !== currHead.rowTop) {
          if (slurStartSeg && slurStartSeg !== prevTail) {
            drawPhraseSlur(slurStartSeg, prevTail);
          }
          drawSegmentTie(prevTail, currHead);
          slurStartSeg = currHead;
          slurPrevSeg = currHead;
          slurCount = 1;
          continue;
        }

        if (!slurStartSeg) {
          slurStartSeg = prevTail;
          slurPrevSeg = currHead;
          slurCount = 2;
        } else {
          slurPrevSeg = currHead;
          slurCount += 1;
        }

        const crossesMeasure = prevTail.measureIndex !== currHead.measureIndex;
        if (slurCount >= 4 && !crossesMeasure) {
          flushSlur();
        }
      }
      flushSlur();
    } else {
      for (let index = 1; index < noteAnchors.length; index += 1) {
        const previous = noteAnchors[index - 1];
        const current = noteAnchors[index];
        const explicitSlur = previous.slurToNext
          || (previous.slurId !== null && previous.slurId === current.slurId);
        if (!explicitSlur || !areContiguousNotes(previous, current)) {
          continue;
        }
        const prevTail = (segmentsByEvent.get(previous.id) || [previous]).slice(-1)[0];
        const currHead = (segmentsByEvent.get(current.id) || [current])[0];
        if (previous.pitch === current.pitch) {
          drawSegmentTie(prevTail, currHead);
        } else {
          drawPhraseSlur(prevTail, currHead);
        }
      }
    }

    if (genreStyle === "Pop/Rock") {
      noteAnchors.forEach((note, index) => {
        if (note.pitch <= 80) {
          return;
        }
        const previousPitch = index > 0 ? noteAnchors[index - 1].pitch : note.pitch;
        const label = document.createElement("span");
        label.className = "score-label";
        label.textContent = note.pitch > previousPitch ? "Scoop" : "Fall";
        label.style.left = `${note.x + 8}px`;
        label.style.top = `${Math.max(8, note.rowTop - 16)}px`;
        container.appendChild(label);
      });
    }

    noteAnchors.sort((left, right) => left.start - right.start);
    cursorAnchors.sort((left, right) => left.start - right.start || left.measureIndex - right.measureIndex || left.x - right.x);
    for (const anchor of cursorAnchors) {
      anchor.rowEndX = rowEndXByRowTop.get(anchor.rowTop) ?? anchor.x;
    }

    const totalDuration = Math.max(
      0,
      ...noteAnchors.map((note) => note.start + note.duration)
    );
    window.scoreRenderData = {
      notes: noteAnchors,
      cursorAnchors,
      tiedSegments: [...segmentsByEvent.values()].flat(),
      totalDuration,
      width,
      lineCount,
      measureCount: timeline.measureCount,
      measureDuration: timeline.measureDuration,
      measureStartTimes,
      beatSeconds: timeline.beatSeconds,
      beatUnitSeconds: timeline.beatUnitSeconds,
      beatsPerMeasure: (METER_CONFIGS[timeSignature] || METER_CONFIGS["4/4"]).beatsPerMeasure,
      accentBeats: (METER_CONFIGS[timeSignature] || METER_CONFIGS["4/4"]).accentBeats,
    };
    viewport.scrollLeft = 0;
    viewport.scrollTop = 0;
    cursorElement.hidden = true;
    return window.scoreRenderData;
  }

  window.renderSaxophoneScore = renderSaxophoneScore;
})();
