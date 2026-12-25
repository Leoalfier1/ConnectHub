import logging
import os
import shutil
import threading
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.services.language import LanguageModel

logger = logging.getLogger(__name__)

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODEL_PATH = BACKEND_ROOT / "models" / "lid.176.ftz"
DEFAULT_MODEL_URL = "https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.ftz"
_lock = threading.Lock()
_cached_model: LanguageModel | None = None
_model_unavailable = False


class FastTextLanguageModel:
    def __init__(self, path: Path):
        self.path = path
        self._model: object | None = None

    def predict(self, text: str, k: int = 3) -> tuple[list[str], list[float]]:
        if self._model is None:
            import fasttext

            self._model = fasttext.load_model(str(self.path))
        labels, probabilities = self._model.predict(text.replace("\r", " ").replace("\n", " "), k=k)
        return [str(label) for label in labels], [float(value) for value in probabilities]


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _unavailable_reason(exc: Exception) -> str:
    if isinstance(exc, ImportError):
        return "fasttext is not installed in this Python environment; install fasttext-predict==0.9.2.4"
    if isinstance(exc, FileNotFoundError):
        return "language model file is missing and could not be downloaded"
    if isinstance(exc, OSError):
        return "language model file could not be read or downloaded"
    if isinstance(exc, ValueError) and "https" in str(exc):
        return "LANGUAGE_MODEL_URL must use https"
    return type(exc).__name__


def _model_path() -> Path:
    configured = os.getenv("LANGUAGE_MODEL_FILE", "").strip()
    path = Path(configured) if configured else DEFAULT_MODEL_PATH
    return path if path.is_absolute() else BACKEND_ROOT / path


def _download_model(path: Path) -> None:
    url = os.getenv("LANGUAGE_MODEL_URL", "").strip() or DEFAULT_MODEL_URL
    if urlparse(url).scheme != "https":
        raise ValueError("LANGUAGE_MODEL_URL must use https")
    timeout = max(1.0, _env_float("LANGUAGE_MODEL_TIMEOUT", 30.0))
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".part")
    request = Request(url, headers={"User-Agent": "ConnectHub-langid/1.0"})
    try:
        with urlopen(request, timeout=timeout) as response, partial.open("wb") as target:
            shutil.copyfileobj(response, target)
        if partial.stat().st_size == 0:
            raise OSError("downloaded language model is empty")
        partial.replace(path)
    except Exception:
        partial.unlink(missing_ok=True)
        raise


def _ensure_model_file() -> Path:
    path = _model_path()
    if path.is_file() and path.stat().st_size > 0:
        return path
    if os.getenv("LANGUAGE_MODEL_AUTO_DOWNLOAD", "true").strip().casefold() not in ("1", "true", "yes"):
        raise FileNotFoundError("language model is not available locally")
    _download_model(path)
    return path


def reset_model_cache() -> None:
    global _cached_model, _model_unavailable
    with _lock:
        _cached_model = None
        _model_unavailable = False


def get_model() -> LanguageModel | None:
    global _cached_model, _model_unavailable
    if os.getenv("LANGUAGE_DETECTOR", "fasttext").strip().casefold() != "fasttext":
        return None
    if _cached_model is not None:
        return _cached_model
    if _model_unavailable:
        return None

    with _lock:
        if _cached_model is not None:
            return _cached_model
        if _model_unavailable:
            return None
        try:
            model = FastTextLanguageModel(_ensure_model_file())
            model.predict("language check", k=1)
            _cached_model = model
        except Exception as exc:
            logger.warning(
                "Language identification model unavailable (%s); using marker heuristic",
                _unavailable_reason(exc),
            )
            _model_unavailable = True
            return None
    return _cached_model
