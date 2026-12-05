(function () {
  const playButton = document.getElementById("play-toggle");
  const tempoSelect = document.getElementById("tempo-scale");
  const metronomeToggle = document.getElementById("metronome-enabled");
  const viewport = document.getElementById("score-viewport");
  const cursor = document.getElementById("timeline-cursor");
  const status = document.getElementById("playback-status");
  const warningButton = document.getElementById("range-warning-open");
  const warningDialog = document.getElementById("range-warning-dialog");
  const scoreSummary = document.getElementById("score-summary");
  const scoreMeterSummary = document.getElementById("score-meter-summary");
  const voiceTabs = [...document.querySelectorAll("[data-track-id]")];
  const clickModeButton = document.getElementById("click-mode-toggle");
  const printScoreButton = document.getElementById("print-score");
  const seekSlider = document.getElementById("playback-seek");
  const playbackTimeReadout = document.getElementById("playback-time");
  const bpmInput = document.getElementById("bpm-input");
  const applyBpmButton = document.getElementById("apply-bpm");
  const tapTempoButton = document.getElementById("tap-tempo");
  const standTimeSignature = document.getElementById("stand-time-signature");
  const songOctaveDownButton = document.getElementById("song-octave-down");
  const songOctaveUpButton = document.getElementById("song-octave-up");
  const globalOctaveReadout = document.getElementById("global-octave-readout");
  const keySignatureReadout = document.getElementById("key-signature-readout");
  const loopEnabledInput = document.getElementById("loop-enabled");
  const loopStartMeasureInput = document.getElementById("loop-start-measure");
  const loopEndMeasureInput = document.getElementById("loop-end-measure");
  let audioContext;
  let scheduledNodes = [];
  let animationFrame = null;
  let playbackPosition = 0;
  let playbackStartTime = 0;
  let playbackSpeed = 1;
  let playing = false;
  let lastAutoScrollX = 0;
  let lastAutoScrollRowTop = null;
  let tapTimestamps = [];
  let tapApplyTimer = null;
  window.scoreInteractionMode = "seek";

  function formatClock(seconds) {
    const safeSeconds = Math.max(0, Math.floor(seconds || 0));
    const mins = Math.floor(safeSeconds / 60);
    const secs = safeSeconds % 60;
    return `${mins}:${String(secs).padStart(2, "0")}`;
  }

  function syncScrubberUI() {
    const total = window.scoreRenderData ? Number(window.scoreRenderData.totalDuration || 0) : 0;
    if (seekSlider) {
      seekSlider.max = String(Math.max(0.01, total));
      seekSlider.value = String(Math.min(playbackPosition, total));
    }
    if (playbackTimeReadout) {
      playbackTimeReadout.textContent = `${formatClock(playbackPosition)} / ${formatClock(total)}`;
    }
  }

  function getLoopBounds() {
    const rendered = window.scoreRenderData;
    if (
      !loopEnabledInput
      || !loopEnabledInput.checked
      || !rendered
      || !Array.isArray(rendered.measureStartTimes)
      || rendered.measureStartTimes.length === 0
    ) {
      return { enabled: false, start: 0, end: rendered ? rendered.totalDuration : 0 };
    }
    const maxMeasure = rendered.measureStartTimes.length;
    const rawStart = Math.max(1, Math.min(maxMeasure, parseInt(loopStartMeasureInput?.value || "1", 10) || 1));
    const rawEnd = Math.max(rawStart, Math.min(maxMeasure, parseInt(loopEndMeasureInput?.value || String(maxMeasure), 10) || rawStart));
    const startInfo = rendered.measureStartTimes[rawStart - 1];
    const endInfo = rendered.measureStartTimes[rawEnd - 1];
    return {
      enabled: true,
      start: startInfo ? startInfo.start : 0,
      end: Math.min(rendered.totalDuration, endInfo ? endInfo.end : rendered.totalDuration),
    };
  }

  function syncLoopInputs() {
    const count = window.scoreRenderData && window.scoreRenderData.measureCount
      ? window.scoreRenderData.measureCount
      : 1;
    if (loopStartMeasureInput) {
      loopStartMeasureInput.max = String(count);
      const val = Math.max(1, Math.min(count, parseInt(loopStartMeasureInput.value || "1", 10) || 1));
      loopStartMeasureInput.value = String(val);
    }
    if (loopEndMeasureInput) {
      loopEndMeasureInput.max = String(count);
      const startVal = parseInt(loopStartMeasureInput?.value || "1", 10) || 1;
      const defaultEnd = Math.min(count, Math.max(startVal, parseInt(loopEndMeasureInput.value || String(Math.min(2, count)), 10) || count));
      loopEndMeasureInput.value = String(defaultEnd);
    }
  }

  function getAudioContext() {
    if (!audioContext) {
      const AudioContextConstructor = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextConstructor) {
        throw new Error("Web Audio is not supported in this browser.");
      }
      audioContext = new AudioContextConstructor();
    }
    return audioContext;
  }

  function stopScheduledAudio() {
    for (const node of scheduledNodes) {
      try {
        node.stop();
      } catch (error) {
        if (error.name !== "InvalidStateError") {
          throw error;
        }
      }
    }
    scheduledNodes = [];
  }

  function scheduleTone(context, note, startTime, duration) {
    const oscillator = context.createOscillator();
    const gain = context.createGain();
    const noteStart = Math.max(context.currentTime, startTime);
    const noteEnd = Math.max(noteStart + 0.04, startTime + duration);
    const lowPitchThreshold = 62;
    const lowPitchFloor = 44;
    const lowPitchAmount = Math.max(
      0,
      Math.min(
        1,
        (lowPitchThreshold - note.playbackPitch)
          / (lowPitchThreshold - lowPitchFloor)
      )
    );
    const peakGain = 0.12 + lowPitchAmount * 0.68;
    oscillator.type = "sine";
    oscillator.frequency.value = 440 * Math.pow(2, (note.playbackPitch - 69) / 12);
    gain.gain.setValueAtTime(0.0001, noteStart);
    gain.gain.linearRampToValueAtTime(peakGain, noteStart + 0.01);
    gain.gain.setValueAtTime(peakGain, Math.max(noteStart + 0.02, noteEnd - 0.015));
    gain.gain.linearRampToValueAtTime(0.0001, noteEnd);
    oscillator.connect(gain);
    gain.connect(context.destination);
    oscillator.start(noteStart);
    oscillator.stop(noteEnd + 0.01);
    scheduledNodes.push(oscillator);
  }

  function scheduleMetronome(context, startTime, playbackPosition, totalDuration, speed) {
    if (!metronomeToggle.checked) {
      return;
    }
    const beatSeconds = window.scoreRenderData.beatUnitSeconds
      || window.scoreRenderData.beatSeconds;
    const beatsPerMeasure = window.scoreRenderData.beatsPerMeasure || 4;
    const accentBeats = window.scoreRenderData.accentBeats || [0];
    const tolerance = 1e-6;
    const firstBeat = Math.max(
      0,
      playbackPosition < tolerance
        ? 0
        : Math.floor(playbackPosition / beatSeconds)
          + (Math.abs(playbackPosition % beatSeconds) < tolerance ? 0 : 1)
    );
    for (let beat = firstBeat; beat * beatSeconds < totalDuration; beat += 1) {
      const click = context.createOscillator();
      const gain = context.createGain();
      const offset = Math.max(
        0,
        beat * beatSeconds - playbackPosition
      );
      const clickTime = startTime + offset / speed;
      const beatInMeasure = beat % beatsPerMeasure;
      click.frequency.value = accentBeats.includes(beatInMeasure) ? 1200 : 850;
      gain.gain.setValueAtTime(0.08, clickTime);
      gain.gain.exponentialRampToValueAtTime(0.001, clickTime + 0.035);
      click.connect(gain);
      gain.connect(context.destination);
      click.start(clickTime);
      click.stop(clickTime + 0.04);
      scheduledNodes.push(click);
    }
  }

  function schedulePlayback(context) {
    stopScheduledAudio();
    const speed = Number(tempoSelect.value);
    playbackSpeed = speed;
    const startTime = context.currentTime + 0.04;
    const loopBounds = getLoopBounds();
    const effectiveEnd = loopBounds.enabled && loopBounds.end > loopBounds.start
      ? loopBounds.end
      : window.scoreRenderData.totalDuration;
    const remaining = window.scoreRenderData.notes.filter(
      (note) => note.start + note.duration > playbackPosition && note.start < effectiveEnd
    );
    for (const note of remaining) {
      const offset = Math.max(0, note.start - playbackPosition);
      const elapsedInNote = Math.max(0, playbackPosition - note.start);
      const maxRemaining = Math.max(0.06, effectiveEnd - Math.max(playbackPosition, note.start));
      const duration = Math.min(maxRemaining, Math.max(0.06, note.duration - elapsedInNote)) / speed;
      scheduleTone(context, note, startTime + offset / speed, duration);
    }
    scheduleMetronome(
      context,
      startTime,
      playbackPosition,
      effectiveEnd,
      speed
    );
    playbackStartTime = startTime - playbackPosition / speed;
  }

  function setActiveNote(note) {
    let activeElement = note ? note.element : null;
    if (note) {
      const activeSegment = (window.scoreRenderData.tiedSegments || []).find(
        (segment) => {
          const segStart = typeof segment.segmentStart === "number" ? segment.segmentStart : segment.start;
          const segDuration = typeof segment.segmentDuration === "number" ? segment.segmentDuration : segment.duration;
          return segment.id === note.id
            && playbackPosition >= segStart
            && playbackPosition < segStart + segDuration;
        }
      );
      if (activeSegment && activeSegment.element) {
        activeElement = activeSegment.element;
      }
    }
    for (const renderedNote of [
      ...window.scoreRenderData.notes,
      ...(window.scoreRenderData.tiedSegments || []),
    ]) {
      if (renderedNote.element) {
        renderedNote.element.classList.toggle(
          "score-active-note",
          renderedNote.element === activeElement
        );
      }
    }
  }

  function positionAt(time) {
    const anchors = (
      window.scoreRenderData.cursorAnchors
      && window.scoreRenderData.cursorAnchors.length > 0
    )
      ? window.scoreRenderData.cursorAnchors
      : window.scoreRenderData.notes;
    if (!anchors || anchors.length === 0) {
      return { x: 0, rowTop: 24 };
    }
    const nextIndex = anchors.findIndex((anchor) => anchor.start > time);
    const prevIndex = nextIndex === -1 ? anchors.length - 1 : Math.max(0, nextIndex - 1);
    const previous = anchors[prevIndex];
    const next = nextIndex === -1 ? null : anchors[nextIndex];

    if (next && next.rowTop === previous.rowTop) {
      if (next.start <= previous.start) {
        return { x: previous.x, rowTop: previous.rowTop };
      }
      const fraction = Math.max(
        0,
        Math.min(1, (time - previous.start) / (next.start - previous.start))
      );
      return {
        x: previous.x + (next.x - previous.x) * fraction,
        rowTop: previous.rowTop,
      };
    }

    const rowEndX = typeof previous.rowEndX === "number"
      ? Math.max(previous.x, previous.rowEndX)
      : previous.x;
    const fallbackEnd = typeof previous.end === "number"
      ? previous.end
      : previous.start + (previous.duration || 0);
    const endTime = next
      ? next.start
      : Math.max(fallbackEnd, window.scoreRenderData.totalDuration || 0);
    if (endTime <= previous.start) {
      return { x: previous.x, rowTop: previous.rowTop };
    }
    const fraction = Math.max(
      0,
      Math.min(1, (time - previous.start) / (endTime - previous.start))
    );
    return {
      x: previous.x + (rowEndX - previous.x) * fraction,
      rowTop: previous.rowTop,
    };
  }

  function updateCursorForPosition(pos) {
    if (!window.scoreRenderData || !window.scoreRenderData.notes.length) {
      return;
    }
    const activeNote = window.scoreRenderData.notes.find(
      (note) => pos >= note.start && pos < note.start + note.duration
    );
    setActiveNote(activeNote);
    const position = positionAt(pos);
    cursor.style.transform = `translate3d(${position.x - 1}px, ${position.rowTop}px, 0)`;
    cursor.hidden = false;
    return position;
  }

  function animate() {
    if (!playing) {
      return;
    }
    const loopBounds = getLoopBounds();
    const currentTime = Math.max(
      0,
      (getAudioContext().currentTime - playbackStartTime) * playbackSpeed
    );
    if (loopBounds.enabled && loopBounds.end > loopBounds.start && currentTime >= loopBounds.end) {
      playbackPosition = loopBounds.start;
      lastAutoScrollX = 0;
      lastAutoScrollRowTop = null;
      schedulePlayback(getAudioContext());
      updateCursorForPosition(playbackPosition);
      syncScrubberUI();
      animationFrame = window.requestAnimationFrame(animate);
      return;
    }
    playbackPosition = Math.min(currentTime, window.scoreRenderData.totalDuration);
    const position = updateCursorForPosition(playbackPosition);
    syncScrubberUI();
    if (!position) {
      stopPlayback(true);
      return;
    }

    const viewportX = position.x - viewport.scrollLeft;
    const rowChanged = position.rowTop !== lastAutoScrollRowTop;
    if (rowChanged) {
      lastAutoScrollRowTop = position.rowTop;
      lastAutoScrollX = position.x;
    }
    const needsVerticalScroll =
      rowChanged
      && (
        position.rowTop - viewport.scrollTop < 16
        || position.rowTop + 118 > viewport.scrollTop + viewport.clientHeight - 16
      );
    const needsRowReset = rowChanged && position.x < viewport.scrollLeft;
    const needsHorizontalScroll =
      viewportX > viewport.clientWidth * 0.75
      && position.x > lastAutoScrollX;
    if (needsVerticalScroll || needsHorizontalScroll || needsRowReset) {
      lastAutoScrollX = position.x;
      viewport.scrollTo({
        left: Math.max(
          0,
          position.x - (rowChanged ? viewport.clientWidth * 0.15 : viewport.clientWidth * 0.5)
        ),
        top: needsVerticalScroll
          ? Math.max(0, position.rowTop - viewport.clientHeight * 0.25)
          : viewport.scrollTop,
        behavior: rowChanged ? "auto" : "smooth",
      });
    }

    if (playbackPosition >= window.scoreRenderData.totalDuration) {
      stopPlayback(true);
      return;
    }
    animationFrame = window.requestAnimationFrame(animate);
  }

  function stopPlayback(reset) {
    playing = false;
    if (animationFrame !== null) {
      window.cancelAnimationFrame(animationFrame);
      animationFrame = null;
    }
    stopScheduledAudio();
    if (reset) {
      playbackPosition = 0;
      cursor.hidden = true;
      setActiveNote(null);
    }
    syncScrubberUI();
    playButton.textContent = "Play";
    playButton.setAttribute("aria-pressed", "false");
    status.textContent = reset ? "Playback complete." : "Playback paused.";
  }

  window.seekPlaybackTo = (timeSeconds) => {
    const rendered = window.scoreRenderData;
    if (!rendered || !rendered.notes.length) {
      return;
    }
    const clamped = Math.max(0, Math.min(rendered.totalDuration, Number(timeSeconds) || 0));
    playbackPosition = clamped;
    lastAutoScrollX = 0;
    lastAutoScrollRowTop = null;
    updateCursorForPosition(clamped);
    syncScrubberUI();
    if (playing) {
      schedulePlayback(getAudioContext());
      status.textContent = `Jumped to ${formatClock(clamped)}.`;
    } else {
      status.textContent = `Cursor positioned at ${formatClock(clamped)}.`;
    }
  };

  function updateRangeWarnings() {
    if (!globalScoreData || !globalScoreData.processed_notes) {
      return;
    }
    const adjustedNotes = globalScoreData.processed_notes.filter(
      (note) => note.shifted_up || note.shifted_down
    );
    const warningButtonElement = document.getElementById("range-warning-open");
    const warningAlert = document.getElementById("range-alert");
    const warningCount = document.getElementById("range-alert-count");
    const warningPhraseCount = document.getElementById("range-alert-phrases");
    const adjustedCount = document.getElementById("adjusted-notes-count");
    const warningNone = document.getElementById("range-warning-none");
    const detailsNone = document.getElementById("range-details-none");
    const warningLists = [
      document.getElementById("range-warning-list"),
      document.getElementById("range-details-list"),
    ];

    const phraseGroups = new Map();
    const warningEntries = [];
    for (const note of adjustedNotes) {
      const direction = note.pitch > note.transposed_pitch ? "up" : "down";
      if (note.phrase_shifted_up || note.phrase_shifted_down) {
        const key = `${note.phrase_id}:${direction}`;
        if (!phraseGroups.has(key)) {
          phraseGroups.set(key, {
            phraseId: note.phrase_id,
            direction,
            count: 0,
            noteId: note.id,
          });
        }
        phraseGroups.get(key).count += 1;
      } else {
        warningEntries.push({
          noteId: note.id,
          message: `Note MIDI ${note.transposed_pitch} shifted ${direction} to ${note.pitch}.`,
        });
      }
    }
    for (const phrase of phraseGroups.values()) {
      warningEntries.push({
        noteId: phrase.noteId,
        phraseId: phrase.phraseId,
        message:
          `Phrase ${Number(phrase.phraseId) + 1} shifted ${phrase.direction} ` +
          `across ${phrase.count} note${phrase.count === 1 ? "" : "s"}.`,
      });
    }
    warningEntries.sort((left, right) => left.message.localeCompare(right.message));
    const affectedPhrases = new Set(
      adjustedNotes.map((note) => note.phrase_id)
    ).size;

    if (warningButtonElement) {
      warningButtonElement.disabled = warningEntries.length === 0;
      warningButtonElement.textContent = `Range warnings (${warningEntries.length})`;
    }
    if (warningAlert) warningAlert.hidden = warningEntries.length === 0;
    if (warningCount) warningCount.textContent = String(adjustedNotes.length);
    if (warningPhraseCount) warningPhraseCount.textContent = String(affectedPhrases);
    if (adjustedCount) adjustedCount.textContent = String(adjustedNotes.length);
    if (warningNone) warningNone.hidden = adjustedNotes.length > 0;
    if (detailsNone) detailsNone.hidden = adjustedNotes.length > 0;

    for (const list of warningLists) {
      if (!list) continue;
      list.hidden = warningEntries.length === 0;
      list.replaceChildren(...warningEntries.map((entry) => {
        const item = document.createElement("li");
        const row = document.createElement("div");
        row.className = "warning-item-row";

        const jumpLabel = document.createElement("span");
        jumpLabel.textContent = entry.message;
        jumpLabel.tabIndex = 0;
        jumpLabel.setAttribute("role", "button");
        jumpLabel.title = "Jump to this range adjustment in the score.";
        jumpLabel.addEventListener("click", () => focusRangeNote(entry.noteId));
        jumpLabel.addEventListener("keydown", (event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            focusRangeNote(entry.noteId);
          }
        });
        row.appendChild(jumpLabel);

        if (entry.phraseId !== undefined && typeof globalSessionId === "string") {
          const actions = document.createElement("span");
          actions.className = "warning-item-actions";
          for (const [label, delta] of [["-1 Oct", -1], ["+1 Oct", 1]]) {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "btn-secondary btn-compact";
            btn.textContent = label;
            btn.addEventListener("click", (event) => {
              event.stopPropagation();
              adjustScoreOnServer({ phrase_id: entry.phraseId, phrase_octave_delta: delta });
            });
            actions.appendChild(btn);
          }
          row.appendChild(actions);
        }

        item.appendChild(row);
        return item;
      }));
    }
  }

  function focusRangeNote(noteId) {
    const note = window.scoreRenderData.notes.find(
      (candidate) => candidate.id === noteId
    );
    if (!note || !note.element) {
      return;
    }
    viewport.scrollTo({
      left: Math.max(0, note.x - viewport.clientWidth * 0.5),
      top: Math.max(0, note.rowTop - viewport.clientHeight * 0.25),
      behavior: "smooth",
    });
    note.element.classList.add("score-range-focus");
    window.setTimeout(() => note.element.classList.remove("score-range-focus"), 900);
  }

  function switchVoice(trackId) {
    const trackData = globalScoreData.tracks && globalScoreData.tracks[trackId];
    if (!trackData || globalScoreData.selected_track === trackId) {
      return;
    }

    const wasPlaying = playing;
    if (wasPlaying) {
      playbackPosition = Math.max(
        0,
        (getAudioContext().currentTime - playbackStartTime) * playbackSpeed
      );
      stopScheduledAudio();
    }
    const tracks = globalScoreData.tracks;
    Object.assign(globalScoreData, trackData);
    globalScoreData.tracks = tracks;
    globalScoreData.selected_track = trackId;
    lastAutoScrollX = 0;
    lastAutoScrollRowTop = null;
    playbackPosition = Math.min(
      playbackPosition,
      Math.max(0, ...globalScoreData.processed_notes.map(
        (note) => note.start + note.duration
      ))
    );
    voiceTabs.forEach((tab) => {
      tab.setAttribute("aria-selected", String(tab.dataset.trackId === trackId));
    });
    scoreSummary.textContent =
      `${globalScoreData.summary_stats.total_notes} notes · ${Math.round(Number(globalScoreData.bpm || 120))} BPM`;
    updateRangeWarnings();
    window.renderSaxophoneScore(globalScoreData, globalGenreStyle);
    syncLoopInputs();
    syncScrubberUI();

    if (wasPlaying) {
      schedulePlayback(getAudioContext());
      status.textContent = "Playing synthesized concert-pitch reference.";
    } else {
      status.textContent = `Showing ${globalScoreData.track_labels[trackId]}.`;
    }
  }

  window.toggleNoteOctave = (noteId) => {
    const note = globalScoreData.processed_notes.find(
      (candidate) => candidate.id === noteId
    );
    if (!note) {
      status.textContent = "Could not find the selected score note.";
      return;
    }

    const profile = globalScoreData.profile;
    const lowestPitch = profile.horn_type === "Baritone" && profile.has_low_a ? 57 : 58;
    const highestPitch = profile.skill_level === "Advanced"
      ? profile.altissimo_enabled ? 96 : 91
      : 89;

    stopPlayback(false);
    if (note.manual_override) {
      note.pitch = note.range_adjusted_pitch;
      note.manual_override = false;
    } else {
      const candidates = note.range_adjusted_pitch > note.transposed_pitch
        ? [note.range_adjusted_pitch - 12, note.range_adjusted_pitch + 12]
        : note.range_adjusted_pitch < note.transposed_pitch
          ? [note.range_adjusted_pitch + 12, note.range_adjusted_pitch - 12]
          : [note.range_adjusted_pitch + 12, note.range_adjusted_pitch - 12];
      const alternatePitch = candidates.find(
        (pitch) => pitch >= lowestPitch && pitch <= highestPitch
      );
      if (alternatePitch === undefined) {
        status.textContent = "No alternate octave fits the selected range.";
        return;
      }
      note.pitch = alternatePitch;
      note.manual_override = true;
    }

    const pitchDifference = note.pitch - note.range_adjusted_pitch;
    note.playbackPitch = typeof note.original_pitch === "number"
      ? note.original_pitch + pitchDifference
      : note.pitch;
    note.shifted_up = note.pitch > note.transposed_pitch;
    note.shifted_down = note.pitch < note.transposed_pitch;
    updateRangeWarnings();
    window.renderSaxophoneScore(globalScoreData, globalGenreStyle);
    status.textContent = note.manual_override
      ? `Note ${note.id} adjusted to MIDI ${note.pitch} for this view. Click again to revert.`
      : `Note ${note.id} restored to MIDI ${note.pitch}.`;
  };

  async function adjustScoreOnServer(payload) {
    if (typeof globalSessionId !== "string") {
      return;
    }
    const wasPlaying = playing;
    if (wasPlaying) {
      stopPlayback(false);
    }
    status.textContent = "Updating score...";
    try {
      const response = await fetch(`/session/${encodeURIComponent(globalSessionId)}/adjust`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        body: JSON.stringify(payload),
      });
      const result = await response.json();
      if (!response.ok || !result.score_data) {
        throw new Error(result.error || "Could not update session score.");
      }

      Object.keys(globalScoreData).forEach((key) => {
        delete globalScoreData[key];
      });
      Object.assign(globalScoreData, result.score_data);

      const bpmRounded = Math.round(Number(globalScoreData.bpm || 120));
      const meter = globalScoreData.time_signature || "4/4";
      if (scoreSummary) {
        scoreSummary.textContent = `${globalScoreData.summary_stats.total_notes} notes · ${bpmRounded} BPM`;
      }
      if (scoreMeterSummary) {
        scoreMeterSummary.textContent = `${meter} · ${bpmRounded} BPM`;
      }
      if (bpmInput) {
        bpmInput.value = String(bpmRounded);
      }
      if (standTimeSignature) {
        standTimeSignature.value = meter;
      }
      if (globalOctaveReadout) {
        const gshift = Number(globalScoreData.global_octave_shift || 0);
        globalOctaveReadout.textContent = gshift > 0 ? `+${gshift} oct` : `${gshift} oct`;
      }
      if (keySignatureReadout) {
        keySignatureReadout.textContent =
          globalScoreData.key_signature || "not enough notes to estimate";
      }

      playbackPosition = 0;
      lastAutoScrollX = 0;
      lastAutoScrollRowTop = null;
      updateRangeWarnings();
      window.renderSaxophoneScore(globalScoreData, globalGenreStyle);
      syncLoopInputs();
      syncScrubberUI();
      status.textContent = `Updated score (${meter} · ${bpmRounded} BPM).`;
    } catch (error) {
      status.textContent = error.message;
    }
  }

  async function startPlayback() {
    const rendered = window.scoreRenderData;
    if (!rendered || rendered.notes.length === 0) {
      status.textContent = "There are no notes to play.";
      return;
    }
    const context = getAudioContext();
    await context.resume();
    const loopBounds = getLoopBounds();
    if (loopBounds.enabled && loopBounds.end > loopBounds.start) {
      if (playbackPosition < loopBounds.start || playbackPosition >= loopBounds.end) {
        playbackPosition = loopBounds.start;
      }
    } else if (playbackPosition >= rendered.totalDuration) {
      playbackPosition = 0;
    }
    schedulePlayback(context);
    playing = true;
    playButton.textContent = "Pause";
    playButton.setAttribute("aria-pressed", "true");
    status.textContent = "Playing synthesized concert-pitch reference.";
    animationFrame = window.requestAnimationFrame(animate);
  }

  playButton.addEventListener("click", () => {
    if (playing) {
      playbackPosition = Math.max(
        0,
        (getAudioContext().currentTime - playbackStartTime) * playbackSpeed
      );
      stopPlayback(false);
    } else {
      startPlayback().catch((error) => {
        status.textContent = error.message;
      });
    }
  });

  warningButton.addEventListener("click", () => {
    if (typeof warningDialog.showModal === "function") {
      warningDialog.showModal();
    }
  });

  tempoSelect.addEventListener("change", () => {
    if (playing) {
      playbackPosition = Math.max(
        0,
        (getAudioContext().currentTime - playbackStartTime) * playbackSpeed
      );
      schedulePlayback(getAudioContext());
    }
  });

  metronomeToggle.addEventListener("change", () => {
    if (playing) {
      playbackPosition = Math.max(
        0,
        (getAudioContext().currentTime - playbackStartTime) * playbackSpeed
      );
      schedulePlayback(getAudioContext());
    }
  });

  if (clickModeButton) {
    clickModeButton.addEventListener("click", () => {
      const nextMode = window.scoreInteractionMode === "seek" ? "octave" : "seek";
      window.scoreInteractionMode = nextMode;
      clickModeButton.setAttribute("aria-pressed", String(nextMode === "octave"));
      clickModeButton.textContent = nextMode === "seek"
        ? "Note click: Seek"
        : "Note click: Toggle octave";
      status.textContent = nextMode === "seek"
        ? "Click any note to jump playback cursor (Shift+Click toggles octave)."
        : "Click any note to shift its octave.";
    });
  }

  if (printScoreButton) {
    printScoreButton.addEventListener("click", () => window.print());
  }

  if (seekSlider) {
    seekSlider.addEventListener("input", () => {
      window.seekPlaybackTo(Number(seekSlider.value));
    });
  }

  if (applyBpmButton && bpmInput) {
    const commitBpm = () => {
      const parsed = Math.max(40, Math.min(240, Math.round(Number(bpmInput.value) || 120)));
      bpmInput.value = String(parsed);
      adjustScoreOnServer({ bpm: parsed });
    };
    applyBpmButton.addEventListener("click", commitBpm);
    bpmInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        commitBpm();
      }
    });
  }

  if (tapTempoButton && bpmInput) {
    tapTempoButton.addEventListener("click", () => {
      const now = performance.now();
      if (tapTimestamps.length > 0 && now - tapTimestamps[tapTimestamps.length - 1] > 2000) {
        tapTimestamps = [];
      }
      tapTimestamps.push(now);
      if (tapTimestamps.length > 5) {
        tapTimestamps.shift();
      }
      if (tapTimestamps.length >= 2) {
        let sumIntervals = 0;
        for (let idx = 1; idx < tapTimestamps.length; idx += 1) {
          sumIntervals += tapTimestamps[idx] - tapTimestamps[idx - 1];
        }
        const avgMs = sumIntervals / (tapTimestamps.length - 1);
        const tappedBpm = Math.max(40, Math.min(240, Math.round(60000 / avgMs)));
        bpmInput.value = String(tappedBpm);
        status.textContent = `Tapped ${tappedBpm} BPM...`;
        if (tapApplyTimer) {
          window.clearTimeout(tapApplyTimer);
        }
        tapApplyTimer = window.setTimeout(() => {
          adjustScoreOnServer({ bpm: tappedBpm });
        }, 450);
      } else {
        status.textContent = "Tap again to set tempo...";
      }
    });
  }

  if (standTimeSignature) {
    standTimeSignature.addEventListener("change", () => {
      adjustScoreOnServer({ time_signature: standTimeSignature.value });
    });
  }

  if (songOctaveDownButton) {
    songOctaveDownButton.addEventListener("click", () => {
      adjustScoreOnServer({ global_octave_delta: -1 });
    });
  }

  if (songOctaveUpButton) {
    songOctaveUpButton.addEventListener("click", () => {
      adjustScoreOnServer({ global_octave_delta: 1 });
    });
  }

  [loopEnabledInput, loopStartMeasureInput, loopEndMeasureInput].forEach((control) => {
    if (!control) return;
    control.addEventListener("change", () => {
      syncLoopInputs();
      if (playing) {
        const bounds = getLoopBounds();
        if (bounds.enabled && (playbackPosition < bounds.start || playbackPosition >= bounds.end)) {
          playbackPosition = bounds.start;
        }
        schedulePlayback(getAudioContext());
      }
    });
  });

  voiceTabs.forEach((tab) => {
    tab.addEventListener("click", () => switchVoice(tab.dataset.trackId));
  });

  window.addEventListener("beforeunload", () => {
    stopScheduledAudio();
    if (audioContext) {
      audioContext.close();
    }
  });

  try {
    scoreSummary.textContent =
      `${globalScoreData.summary_stats.total_notes} notes · ${Math.round(Number(globalScoreData.bpm || 120))} BPM`;
    updateRangeWarnings();
    window.renderSaxophoneScore(globalScoreData, globalGenreStyle);
    syncLoopInputs();
    syncScrubberUI();
  } catch (error) {
    console.error("Could not render the score:", error);
    status.textContent = error.message;
  }
})();
