import os

os.environ.setdefault("LANGUAGE_DETECTOR", "heuristic")
os.environ.setdefault("LANGUAGE_MODEL_AUTO_DOWNLOAD", "false")
os.environ.setdefault("SAREC_WARMUP", "false")
os.environ.setdefault("EMBEDDING_BACKEND", "stub")
os.environ["GEMINI_API_KEY"] = ""
os.environ["GEMINI_MODEL"] = ""
