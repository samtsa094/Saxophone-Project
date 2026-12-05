import os


class Config:
    APP_ENV = os.environ.get("APP_ENV", "production").strip().lower()
    SECRET_KEY = os.environ.get("SECRET_KEY")
    MAX_CONTENT_LENGTH = 25 * 1024 * 1024
    UPLOAD_FOLDER = os.path.join("instance", "uploads")
    MAX_WORKERS = 2
    DEFAULT_BPM = 120.0
    MINIMUM_FREQUENCY_HZ = 80.0
    MAXIMUM_FREQUENCY_HZ = 3500.0
    ONSET_THRESHOLD = (
        float(os.environ["ONSET_THRESHOLD"])
        if os.environ.get("ONSET_THRESHOLD")
        else None
    )
    FRAME_THRESHOLD = (
        float(os.environ["FRAME_THRESHOLD"])
        if os.environ.get("FRAME_THRESHOLD")
        else None
    )
    MINIMUM_NOTE_LENGTH_MS = (
        float(os.environ["MINIMUM_NOTE_LENGTH_MS"])
        if os.environ.get("MINIMUM_NOTE_LENGTH_MS")
        else None
    )
    MAX_CACHE_ITEMS = int(os.environ.get("MAX_CACHE_ITEMS", "30"))
    SUPPORTED_TIME_SIGNATURES = ("4/4", "3/4", "6/8")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
