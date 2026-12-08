import concurrent.futures
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from copy import deepcopy
from typing import Any

from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.utils import secure_filename

from config import Config
from utils.audio_processor import (
    DEMO_EVENTS,
    estimate_key_signature,
    transcribe_audio,
)
from utils.sax_engine import process_melody_data
from utils.voice_extractor import extract_monophonic_skyline


LOGGER = logging.getLogger(__name__)
HORN_TYPES = ("Alto", "Tenor", "Soprano", "Baritone")
SKILL_LEVELS = ("Beginner", "Intermediate", "Advanced")
MUSICAL_STYLES = ("Classical", "Pop/Rock", "Studio")
SENSITIVITY_LEVELS = ("simple", "balanced", "dense")
VOICE_PREFERENCES = ("lead", "harmony", "all_voices")
VOICE_LABELS = {
    "lead": "Lead Melody",
    "harmony": "Harmony Line",
    "all_voices": "Full Polyphony (Raw)",
}
ALLOWED_AUDIO_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".m4a",
    ".flac",
    ".ogg",
    ".aac",
    ".aiff",
    ".aif",
    ".opus",
    ".wma",
    ".mid",
    ".midi",
}
DEMO_SESSION_ID = "demo-session"


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)
    if test_config is not None:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        if app.config.get("APP_ENV") == "development":
            app.config["SECRET_KEY"] = "development-only-secret-not-for-production"
        else:
            raise RuntimeError(
                "SECRET_KEY must be set in the environment outside development."
            )

    upload_folder = app.config["UPLOAD_FOLDER"]
    if not os.path.isabs(upload_folder):
        upload_folder = os.path.join(app.root_path, upload_folder)
    os.makedirs(upload_folder, exist_ok=True)
    app.config["UPLOAD_FOLDER"] = upload_folder
    session_folder = app.config.get("SESSION_FOLDER") or os.path.join(
        upload_folder, "sessions"
    )
    os.makedirs(session_folder, exist_ok=True)
    safe_session_id_re = re.compile(r"^[A-Za-z0-9_-]{1,80}$")

    executor = concurrent.futures.ThreadPoolExecutor(
        max_workers=app.config["MAX_WORKERS"],
        thread_name_prefix="saxophone-audio",
    )
    state_lock = threading.RLock()
    sessions: OrderedDict[str, dict[str, Any]] = OrderedDict()
    jobs: OrderedDict[str, dict[str, Any]] = OrderedDict()
    audio_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
    max_cache_items = max(1, int(app.config["MAX_CACHE_ITEMS"]))

    def evict_oldest(cache: OrderedDict[str, dict[str, Any]]) -> None:
        while len(cache) > max_cache_items:
            cache.popitem(last=False)

    def touch(cache: OrderedDict[str, dict[str, Any]], key: str) -> None:
        if key in cache:
            cache.move_to_end(key)

    def _session_file_path(session_id: str) -> str | None:
        if not safe_session_id_re.match(session_id or ""):
            return None
        return os.path.join(session_folder, f"{session_id}.json")

    def _persist_session(record: dict[str, Any]) -> None:
        session_id = str(record.get("id", ""))
        if not session_id or session_id == DEMO_SESSION_ID:
            return
        file_path = _session_file_path(session_id)
        if file_path is None:
            return
        payload = json.dumps(record, separators=(",", ":"))
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=session_folder,
            prefix=f"sess-{session_id[:12]}-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            handle.write(payload)
            temp_path = handle.name
        os.replace(temp_path, file_path)

    def _load_session(session_id: str) -> dict[str, Any] | None:
        with state_lock:
            existing = sessions.get(session_id)
            if existing is not None:
                return deepcopy(existing)

        file_path = _session_file_path(session_id)
        if file_path is None or not os.path.exists(file_path):
            return None
        try:
            with open(file_path, encoding="utf-8") as handle:
                loaded = json.load(handle)
        except (OSError, ValueError):
            LOGGER.warning("Could not read saved session %s", session_id)
            return None

        with state_lock:
            sessions[session_id] = deepcopy(loaded)
            sessions.move_to_end(session_id)
            evict_oldest(sessions)
        return loaded

    def _list_recent_sessions(limit: int = 5) -> list[dict[str, Any]]:
        summaries: dict[str, dict[str, Any]] = {}
        with state_lock:
            for sid, item in sessions.items():
                if sid == DEMO_SESSION_ID:
                    continue
                score = item.get("score_data", {})
                profile_info = score.get("profile", {})
                summaries[sid] = {
                    "id": sid,
                    "title": item.get("title", "Prepared Session"),
                    "genre_style": item.get("genre_style", "Classical"),
                    "horn_type": profile_info.get("horn_type", "Alto"),
                    "time_signature": score.get("time_signature", "4/4"),
                    "bpm": score.get("bpm", app.config["DEFAULT_BPM"]),
                    "updated_at": float(item.get("updated_at", 0.0)),
                }

        try:
            filenames = os.listdir(session_folder)
        except OSError:
            filenames = []
        for name in filenames:
            if not name.endswith(".json"):
                continue
            sid = name[:-5]
            if sid == DEMO_SESSION_ID or sid in summaries:
                continue
            full_path = os.path.join(session_folder, name)
            try:
                with open(full_path, encoding="utf-8") as handle:
                    item = json.load(handle)
                score = item.get("score_data", {})
                profile_info = score.get("profile", {})
                summaries[sid] = {
                    "id": sid,
                    "title": item.get("title", "Prepared Session"),
                    "genre_style": item.get("genre_style", "Classical"),
                    "horn_type": profile_info.get("horn_type", "Alto"),
                    "time_signature": score.get("time_signature", "4/4"),
                    "bpm": score.get("bpm", app.config["DEFAULT_BPM"]),
                    "updated_at": float(
                        item.get("updated_at") or os.path.getmtime(full_path)
                    ),
                }
            except (OSError, ValueError):
                continue

        ordered = sorted(
            summaries.values(),
            key=lambda entry: entry["updated_at"],
            reverse=True,
        )
        return ordered[:limit]

    app.extensions["score_sessions"] = sessions
    app.extensions["audio_jobs"] = jobs
    app.extensions["audio_cache"] = audio_cache
    app.extensions["audio_state_lock"] = state_lock
    app.extensions["audio_executor"] = executor

    demo_profile = {
        "horn_type": "Alto",
        "skill_level": "Intermediate",
        "has_low_a": False,
        "altissimo_enabled": False,
    }
    demo_score = process_melody_data(
        DEMO_EVENTS,
        demo_profile["horn_type"],
        demo_profile["skill_level"],
        demo_profile["has_low_a"],
        demo_profile["altissimo_enabled"],
        app.config["DEFAULT_BPM"],
    )
    demo_score["key_signature"] = estimate_key_signature(
        demo_score["processed_notes"]
    )
    sessions[DEMO_SESSION_ID] = {
        "id": DEMO_SESSION_ID,
        "title": "Demo Session",
        "status": "demo",
        "genre_style": "Classical",
        "score_data": demo_score,
        "profile": demo_profile,
        "raw_events": deepcopy(DEMO_EVENTS),
        "lead_events": deepcopy(DEMO_EVENTS),
        "harmony_events": [],
        "source": "demo",
        "time_signature": "4/4",
        "voice_preference": "lead",
        "processing_notice": "Illustrative demo melody; no audio has been transcribed.",
    }

    @app.context_processor
    def inject_demo_session_id() -> dict[str, Any]:
        return {
            "demo_session_id": DEMO_SESSION_ID,
            "recent_sessions": _list_recent_sessions(),
        }

    def ensure_profile_defaults() -> None:
        session.setdefault("horn_type", "Alto")
        session.setdefault("skill_level", "Intermediate")
        session.setdefault("has_low_a", False)
        session.setdefault("altissimo_enabled", False)

    @app.route("/", methods=["GET", "POST"])
    def dashboard():
        ensure_profile_defaults()

        if request.method == "POST":
            horn_type = request.form.get("horn_type")
            skill_level = request.form.get("skill_level")
            low_a_value = request.form.get("has_low_a")
            altissimo_value = request.form.get("altissimo_enabled")

            if (
                horn_type not in HORN_TYPES
                or skill_level not in SKILL_LEVELS
                or low_a_value not in (None, "on")
                or altissimo_value not in (None, "on")
            ):
                return (
                    render_template(
                        "profile.html",
                        horn_types=HORN_TYPES,
                        skill_levels=SKILL_LEVELS,
                        error="Choose valid instrument and playing-level settings.",
                    ),
                    400,
                )

            session["horn_type"] = horn_type
            session["skill_level"] = skill_level
            session["has_low_a"] = horn_type == "Baritone" and low_a_value == "on"
            session["altissimo_enabled"] = (
                skill_level == "Advanced" and altissimo_value == "on"
            )
            return redirect(url_for("dashboard"))

        return render_template(
            "profile.html",
            horn_types=HORN_TYPES,
            skill_levels=SKILL_LEVELS,
        )

    def update_job(task_id: str, **updates: Any) -> None:
        with state_lock:
            jobs[task_id].update(updates)

    def _build_score_bundle(
        raw_events: list[dict[str, Any]],
        lead_events: list[dict[str, Any]],
        harmony_events: list[dict[str, Any]],
        profile: dict[str, Any],
        bpm: float,
        source: str,
        base_notice: str | None,
        voice_preference: str,
        time_signature: str,
        global_octave_shift: int | None = None,
        phrase_octave_overrides: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        note_tracks = {
            "lead": lead_events,
            "harmony": harmony_events,
            "all_voices": raw_events,
        }
        overrides = phrase_octave_overrides or {}
        track_scores: dict[str, dict[str, Any]] = {}
        for track_id, events in note_tracks.items():
            score = process_melody_data(
                events,
                profile["horn_type"],
                profile["skill_level"],
                profile["has_low_a"],
                profile["altissimo_enabled"],
                bpm,
                enforce_range=track_id != "all_voices",
                quantization_grid="sixteenth" if track_id == "all_voices" else "eighth",
                time_signature=time_signature,
                global_octave_shift=global_octave_shift if track_id != "all_voices" else 0,
            )
            if track_id != "all_voices" and overrides:
                for note in score["processed_notes"]:
                    delta = int(overrides.get(str(note.get("phrase_id", "")), 0))
                    if delta:
                        shifted = int(note["pitch"]) + 12 * delta
                        if 0 <= shifted <= 127:
                            note["pitch"] = shifted
                            note["range_adjusted_pitch"] = shifted
            score["key_signature"] = estimate_key_signature(score["processed_notes"])
            if track_id == "lead":
                max_lead_duration = max(2.0, (60.0 / float(bpm)) * 4.0)
                for note in score["processed_notes"]:
                    if float(note["duration"]) > max_lead_duration:
                        note["duration"] = round(max_lead_duration, 6)
            track_scores[track_id] = score

        selected_track = voice_preference
        processing_notices = [base_notice] if base_notice else []
        if selected_track == "harmony" and not track_scores["harmony"]["processed_notes"]:
            selected_track = "lead"
            processing_notices.append(
                "No distinct harmony line was detected; the lead melody is shown."
            )
        score_data = deepcopy(track_scores[selected_track])
        score_data["tracks"] = track_scores
        score_data["selected_track"] = selected_track
        score_data["track_labels"] = VOICE_LABELS
        score_data["detection_stats"] = {
            "raw_notes": len(raw_events),
            "lead_notes": len(lead_events),
            "harmony_notes": len(harmony_events),
        }
        score_data["source"] = source
        score_data["time_signature"] = time_signature
        score_data["processing_notice"] = " ".join(processing_notices) or None
        return score_data

    def process_job(
        task_id: str,
        session_id: str,
        audio_path: str,
        file_hash: str,
        profile: dict[str, Any],
        genre_style: str,
        voice_preference: str,
        enable_stem_separation: bool,
        time_signature: str,
        sensitivity: str = "balanced",
        filename: str = "",
    ) -> None:
        try:
            update_job(
                task_id,
                status="processing",
                progress=10,
                step="Analyzing waveforms...",
            )
            with state_lock:
                cached_audio = audio_cache.get(file_hash)

            if cached_audio is None:
                update_job(
                    task_id,
                    progress=35,
                    step=(
                        "Pre-filtering audio and running Basic Pitch inference..."
                        if enable_stem_separation
                        else "Running frequency-bounded Basic Pitch inference..."
                    ),
                )
                transcriber = app.config.get("AUDIO_TRANSCRIBER", transcribe_audio)
                raw_events, bpm, source, notice = transcriber(
                    audio_path,
                    app.config["DEFAULT_BPM"],
                    enable_stem_separation=enable_stem_separation,
                    minimum_frequency=app.config["MINIMUM_FREQUENCY_HZ"],
                    maximum_frequency=app.config["MAXIMUM_FREQUENCY_HZ"],
                    genre_style=genre_style,
                    onset_threshold=app.config["ONSET_THRESHOLD"],
                    frame_threshold=app.config["FRAME_THRESHOLD"],
                    minimum_note_length=app.config["MINIMUM_NOTE_LENGTH_MS"],
                    sensitivity=sensitivity,
                )
                cached_audio = {
                    "events": deepcopy(raw_events),
                    "bpm": bpm,
                    "source": source,
                    "notice": notice,
                }
                with state_lock:
                    audio_cache[file_hash] = deepcopy(cached_audio)
                    touch(audio_cache, file_hash)
                    evict_oldest(audio_cache)
            else:
                with state_lock:
                    touch(audio_cache, file_hash)
                update_job(
                    task_id,
                    progress=55,
                    step="Using cached transcription...",
                )

            update_job(
                task_id,
                progress=60,
                step="Extracting monophonic skyline and harmony line...",
            )
            lead_events, harmony_events = extract_monophonic_skyline(
                cached_audio["events"],
                bpm=cached_audio["bpm"],
            )
            if not lead_events:
                raise ValueError("No playable melody notes remained after cleanup.")

            update_job(
                task_id,
                progress=75,
                step="Quantizing phrases and applying saxophone range limits...",
            )
            note_tracks = {
                "lead": lead_events,
                "harmony": harmony_events,
                "all_voices": cached_audio["events"],
            }
            track_scores: dict[str, dict[str, Any]] = {}
            for track_id, events in note_tracks.items():
                score = process_melody_data(
                    events,
                    profile["horn_type"],
                    profile["skill_level"],
                    profile["has_low_a"],
                    profile["altissimo_enabled"],
                    cached_audio["bpm"],
                    enforce_range=track_id != "all_voices",
                    quantization_grid="sixteenth" if track_id == "all_voices" else "eighth",
                    time_signature=time_signature,
                )
                score["key_signature"] = estimate_key_signature(
                    score["processed_notes"]
                )
                track_scores[track_id] = score

            selected_track = voice_preference
            processing_notices = [cached_audio["notice"]] if cached_audio["notice"] else []
            if selected_track == "harmony" and not track_scores["harmony"]["processed_notes"]:
                selected_track = "lead"
                processing_notices.append(
                    "No distinct harmony line was detected; the lead melody is shown."
                )
            score_data = deepcopy(track_scores[selected_track])
            score_data["tracks"] = track_scores
            score_data["selected_track"] = selected_track
            score_data["track_labels"] = VOICE_LABELS
            score_data["detection_stats"] = {
                "raw_notes": len(cached_audio["events"]),
                "lead_notes": len(lead_events),
                "harmony_notes": len(harmony_events),
            }
            score_data["source"] = cached_audio["source"]
            score_data["time_signature"] = time_signature
            score_data["processing_notice"] = " ".join(processing_notices) or None

            update_job(task_id, progress=90, step="Engraving score tracks...")
            record = {
                "id": session_id,
                "title": "Prepared Session",
                "filename": filename,
                "status": "ready",
                "genre_style": genre_style,
                "sensitivity": sensitivity,
                "score_data": score_data,
                "profile": deepcopy(profile),
                "raw_events": deepcopy(cached_audio["events"]),
                "lead_events": deepcopy(lead_events),
                "harmony_events": deepcopy(harmony_events),
                "source": cached_audio["source"],
                "base_notice": cached_audio["notice"],
                "time_signature": time_signature,
                "voice_preference": score_data["selected_track"],
                "phrase_octave_overrides": {},
                "updated_at": time.time(),
                "processing_notice": score_data["processing_notice"],
            }
            with state_lock:
                sessions[session_id] = record
                sessions.move_to_end(session_id)
                while len(sessions) > max_cache_items:
                    sessions.popitem(last=False)
            _persist_session(record)
            update_job(
                task_id,
                status="completed",
                progress=100,
                step="Session ready.",
                session_url=f"/session/{session_id}",
            )
        except Exception as error:
            LOGGER.exception("Audio processing failed for task %s", task_id)
            update_job(
                task_id,
                status="failed",
                progress=100,
                step="Audio processing failed.",
                error=str(error),
            )
        finally:
            if os.path.exists(audio_path):
                try:
                    os.remove(audio_path)
                except OSError:
                    LOGGER.exception(
                        "Could not remove temporary audio file %s", audio_path
                    )

    @app.route("/upload", methods=["GET", "POST"])
    def upload():
        ensure_profile_defaults()
        if request.method == "GET":
            return render_template(
                "upload.html",
                musical_styles=MUSICAL_STYLES,
                selected_style=MUSICAL_STYLES[0],
                selected_voice="lead",
                sensitivity_levels=SENSITIVITY_LEVELS,
                selected_sensitivity="balanced",
            )

        uploaded_file = request.files.get("audio_file")
        genre_style = request.form.get("genre_style", "")
        if uploaded_file is None or not uploaded_file.filename:
            return jsonify(error="Choose an audio file to continue."), 400
        if genre_style not in MUSICAL_STYLES:
            return jsonify(error="Choose a valid musical style."), 400

        filename = secure_filename(uploaded_file.filename)
        extension = os.path.splitext(filename)[1].lower()
        if extension not in ALLOWED_AUDIO_EXTENSIONS:
            return (
                jsonify(
                    error=(
                        "Choose MP3, WAV, M4A, FLAC, OGG, AAC, AIFF, OPUS, WMA, "
                        "or MIDI audio."
                    )
                ),
                400,
            )
        if not filename:
            return jsonify(error="Choose a valid file name."), 400
        voice_preference = request.form.get("voice_preference", "lead")
        if voice_preference not in VOICE_PREFERENCES:
            return jsonify(error="Choose a valid voice extraction target."), 400
        enable_stem_separation = request.form.get("enable_stem_separation") == "on"
        time_signature = request.form.get("time_signature", "4/4")
        if time_signature not in Config.SUPPORTED_TIME_SIGNATURES:
            return jsonify(error="Choose a valid time signature."), 400
        sensitivity = request.form.get("sensitivity", "balanced")
        if sensitivity not in SENSITIVITY_LEVELS:
            return jsonify(error="Choose a valid note detection sensitivity."), 400

        with tempfile.NamedTemporaryFile(
            dir=app.config["UPLOAD_FOLDER"],
            prefix="audio-",
            suffix=extension,
            delete=False,
        ) as temporary_file:
            audio_path = temporary_file.name
        uploaded_file.save(audio_path)

        digest = hashlib.md5()
        with open(audio_path, "rb") as audio_file:
            for chunk in iter(lambda: audio_file.read(64 * 1024), b""):
                digest.update(chunk)
        file_hash = hashlib.md5(
            (
                f"{digest.hexdigest()}:{int(enable_stem_separation)}:"
                f"{genre_style}:{sensitivity}:"
                f"{app.config['MINIMUM_FREQUENCY_HZ']}:"
                f"{app.config['MAXIMUM_FREQUENCY_HZ']}:"
                f"{app.config['ONSET_THRESHOLD']}:"
                f"{app.config['FRAME_THRESHOLD']}:"
                f"{app.config['MINIMUM_NOTE_LENGTH_MS']}:"
                f"{time_signature}"
            ).encode("ascii")
        ).hexdigest()

        task_id = str(uuid.uuid4())
        session_id = str(uuid.uuid4())
        profile = {
            "horn_type": session["horn_type"],
            "skill_level": session["skill_level"],
            "has_low_a": session["has_low_a"],
            "altissimo_enabled": session["altissimo_enabled"],
        }
        with state_lock:
            jobs[task_id] = {
                "task_id": task_id,
                "session_id": session_id,
                "status": "queued",
                "progress": 0,
                "step": "Queued for processing.",
                "cache_hit": file_hash in audio_cache,
            }
            jobs.move_to_end(task_id)
            while len(jobs) > max_cache_items:
                jobs.popitem(last=False)

        executor.submit(
            process_job,
            task_id,
            session_id,
            audio_path,
            file_hash,
            profile,
            genre_style,
            voice_preference,
            enable_stem_separation,
            time_signature,
            sensitivity,
            filename,
        )
        return (
            jsonify(
                task_id=task_id,
                status_url=url_for("task_status", task_id=task_id),
            ),
            202,
        )

    @app.get("/status/<task_id>")
    def task_status(task_id: str):
        with state_lock:
            job = jobs.get(task_id)
            if job is None:
                abort(404)
            return jsonify(deepcopy(job))

    @app.get("/session/<session_id>")
    def session_view(session_id: str):
        ensure_profile_defaults()
        session_metadata = _load_session(session_id)
        if session_metadata is None:
            abort(404)
        return render_template(
            "stand.html",
            session_metadata=session_metadata,
            score_data=session_metadata["score_data"],
        )

    @app.post("/session/<session_id>/adjust")
    def session_adjust(session_id: str):
        ensure_profile_defaults()
        session_metadata = _load_session(session_id)
        if session_metadata is None:
            abort(404)

        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify(error="Invalid adjustment payload."), 400

        current_score = session_metadata["score_data"]
        bpm = float(payload.get("bpm", current_score.get("bpm", app.config["DEFAULT_BPM"])))
        if bpm < 40.0 or bpm > 240.0:
            return jsonify(error="BPM must be between 40 and 240."), 400

        time_signature = str(
            payload.get(
                "time_signature",
                session_metadata.get("time_signature", current_score.get("time_signature", "4/4")),
            )
        )
        if time_signature not in Config.SUPPORTED_TIME_SIGNATURES:
            return jsonify(error="Choose a valid time signature."), 400

        voice_preference = str(
            payload.get(
                "voice_preference",
                session_metadata.get(
                    "voice_preference",
                    current_score.get("selected_track", "lead"),
                ),
            )
        )
        if voice_preference not in VOICE_PREFERENCES:
            voice_preference = "lead"

        current_shift = int(current_score.get("global_octave_shift", 0))
        if "global_octave_shift" in payload and payload["global_octave_shift"] is not None:
            global_octave_shift = int(payload["global_octave_shift"])
        elif "global_octave_delta" in payload and payload["global_octave_delta"] is not None:
            global_octave_shift = current_shift + int(payload["global_octave_delta"])
        else:
            global_octave_shift = current_shift
        global_octave_shift = max(-3, min(3, global_octave_shift))

        phrase_overrides = dict(session_metadata.get("phrase_octave_overrides") or {})
        if "phrase_id" in payload and "phrase_octave_delta" in payload:
            pid = str(payload["phrase_id"])
            delta = int(payload["phrase_octave_delta"])
            phrase_overrides[pid] = max(-3, min(3, int(phrase_overrides.get(pid, 0)) + delta))

        raw_events = session_metadata.get("raw_events")
        lead_events = session_metadata.get("lead_events")
        harmony_events = session_metadata.get("harmony_events", [])
        profile = session_metadata.get("profile")
        if raw_events is None or lead_events is None or profile is None:
            return jsonify(error="Session does not support re-quantization."), 400

        if session_id == DEMO_SESSION_ID:
            score_data = process_melody_data(
                lead_events,
                profile["horn_type"],
                profile["skill_level"],
                profile["has_low_a"],
                profile["altissimo_enabled"],
                bpm,
                time_signature=time_signature,
                global_octave_shift=global_octave_shift,
            )
            for note in score_data["processed_notes"]:
                delta = int(phrase_overrides.get(str(note.get("phrase_id", "")), 0))
                if delta:
                    shifted = int(note["pitch"]) + 12 * delta
                    if 0 <= shifted <= 127:
                        note["pitch"] = shifted
                        note["range_adjusted_pitch"] = shifted
            score_data["key_signature"] = estimate_key_signature(score_data["processed_notes"])
            score_data["processing_notice"] = session_metadata.get("processing_notice")
        else:
            score_data = _build_score_bundle(
                raw_events=raw_events,
                lead_events=lead_events,
                harmony_events=harmony_events,
                profile=profile,
                bpm=bpm,
                source=session_metadata.get("source", "uploaded-audio"),
                base_notice=session_metadata.get("base_notice"),
                voice_preference=voice_preference,
                time_signature=time_signature,
                global_octave_shift=global_octave_shift,
                phrase_octave_overrides=phrase_overrides,
            )

        updated_record = dict(session_metadata)
        updated_record["score_data"] = score_data
        updated_record["time_signature"] = time_signature
        updated_record["voice_preference"] = score_data.get("selected_track", voice_preference)
        updated_record["phrase_octave_overrides"] = phrase_overrides
        updated_record["updated_at"] = time.time()
        updated_record["processing_notice"] = score_data.get("processing_notice")

        with state_lock:
            sessions[session_id] = updated_record
            sessions.move_to_end(session_id)
        _persist_session(updated_record)
        return jsonify(score_data=score_data)

    @app.errorhandler(413)
    def request_entity_too_large(_error):
        return jsonify(error="Audio files must be 25 MB or smaller."), 413

    return app


if __name__ == "__main__":
    create_app().run()
