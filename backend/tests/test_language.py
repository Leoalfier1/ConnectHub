import pytest

from app.services import language
from app.services.language import detect_language, detection_config_from_env, normalize_text
from app.services.topic import (
    detect_focus_fields,
    detect_requested_topics,
    reset_topic_descriptor_cache,
    topic_config_from_env,
)


class FakeModel:
    def __init__(self, *pairs):
        self.pairs = list(pairs)
        self.calls = []

    def predict(self, text, k=3):
        self.calls.append(text)
        pairs = self.pairs[:k]
        return [label for label, _ in pairs], [score for _, score in pairs]


class BrokenModel:
    def predict(self, text, k=3):
        raise RuntimeError("model failed")


@pytest.mark.parametrize(
    ("question", "label", "expected"),
    [
        ("Unsa ang mga kinahanglanon sa business permit?", "ceb", "ceb"),
        ("Ano ang mga kailangan sa business permit?", "tl", "fil"),
        ("What are the requirements for a business permit?", "en", "en"),
    ],
)
def test_fixed_sentences_in_all_three_languages(question, label, expected):
    model = FakeModel((f"__label__{label}", 0.97))

    detection = detect_language(question, "en", model)

    assert detection == {"language": expected, "confidence": 0.97, "method": "fasttext"}
    assert model.calls == [normalize_text(question)]


def test_marker_words_resolve_unsupported_model_labels():
    cebuano = detect_language("Unsa ang bayad?", "en", FakeModel(("__label__es", 0.9)))
    filipino = detect_language("Magkano ang bayad?", "en", FakeModel(("__label__id", 0.9)))

    assert cebuano["language"] == "ceb"
    assert cebuano["method"] == "markers"
    assert filipino["language"] == "fil"
    assert filipino["method"] == "markers"


def test_short_input_uses_markers_then_ui_language():
    model = FakeModel(("__label__tl", 0.99))

    assert detect_language("Unsa?", "en", model)["language"] == "ceb"
    assert detect_language("hmm", "fil", model) == {
        "language": "fil", "confidence": 0.0, "method": "ui_language",
    }
    assert detect_language("ok", "en", model)["language"] == "en"


def test_low_confidence_uses_marker_words():
    model = FakeModel(("__label__ceb", 0.4), ("__label__tl", 0.35))

    detection = detect_language("Magkano ang bayad?", "en", model)

    assert detection["language"] == "fil"
    assert detection["method"] == "markers"


def test_close_cebuano_filipino_scores_are_broken_by_markers():
    model = FakeModel(("__label__ceb", 0.70), ("__label__tl", 0.55))

    detection = detect_language("Paano magkano kailangan", "en", model)

    assert detection["language"] == "fil"
    assert detection["method"] == "fasttext+markers"


def test_mixed_input_tie_falls_back_to_ui_language():
    model = FakeModel(("__label__ceb", 0.55), ("__label__tl", 0.45))

    detection = detect_language("Unsa ang bayad, ano ang bayad?", "fil", model)

    assert detection["language"] == "fil"
    assert detection["method"] == "markers"


def test_strong_philippine_markers_override_confident_english():
    detection = detect_language(
        "Unsa kinahanglan kailangan?", "en", FakeModel(("__label__en", 0.9))
    )

    assert detection["language"] == "ceb"
    assert detection["method"] == "fasttext+markers"


@pytest.mark.parametrize("text", ["", "   ", "!!!", "123"])
def test_empty_ish_input_never_calls_the_model(text):
    detection = detect_language(text, "fil", BrokenModel())

    assert detection == {"language": "fil", "confidence": 0.0, "method": "ui_language"}


def test_missing_model_keeps_the_heuristic_fallback(monkeypatch):
    monkeypatch.setattr(language, "get_model", lambda: None)

    assert detect_language("Unsa ang requirements?", "en")["language"] == "ceb"
    assert detect_language("Ano ang requirements?", "en")["language"] == "fil"
    english = detect_language("What are the requirements?", "ceb")
    assert english["language"] == "en"
    assert english["method"] == "heuristic"


def test_model_exception_keeps_the_heuristic_fallback(monkeypatch):
    monkeypatch.setattr(language, "get_model", lambda: BrokenModel())

    detection = detect_language("Pila ang bayad?", "en")

    assert detection["language"] == "ceb"
    assert detection["method"] == "heuristic"


def test_normalization_and_invalid_env_defaults(monkeypatch):
    assert normalize_text("  UNSA   ang…bayad!  ") == "unsa ang bayad"

    monkeypatch.setenv("LANGUAGE_MIN_CONFIDENCE", "not-a-number")
    monkeypatch.setenv("LANGUAGE_SHORT_WORDS", "0")
    config = detection_config_from_env()

    assert config.min_confidence == 0.65
    assert config.short_words == 1


@pytest.mark.parametrize(
    ("question", "fil_score", "ceb_score"),
    [
        ("Pila ang bayad sa bag-ong business permit?", 0.690964, 0.288018),
        ("Unsa ang mga kondisyon sa bag-ong business permit?", 0.670369, 0.312286),
        ("Kadugay ba ang pagproseso sa renewal sa PWD ID?", 0.655179, 0.338560),
        ("Pila ka adlaw ang pagproseso sa barangay clearance?", 0.699172, 0.291427),
        ("Asa mahimo ang tricycle permit?", 0.702912, 0.284096),
        ("Unsa ang panahon karon?", 0.706814, 0.287485),
    ],
)
def test_confident_filipino_label_yields_to_exclusive_cebuano_markers(question, fil_score, ceb_score):
    model = FakeModel(("__label__tl", fil_score), ("__label__ceb", ceb_score))

    detection = detect_language(question, "ceb", model)

    assert detection["language"] == "ceb"
    assert detection["method"] == "fasttext+markers"


def test_hyphenated_cebuano_marker_survives_normalization():
    assert normalize_text("Bag-ong permit?") == "bag-ong permit"

    detection = detect_language(
        "Pila ang bayad sa bag-ong permit?", "en", FakeModel(("__label__tl", 0.69))
    )

    assert detection["language"] == "ceb"
    assert detection["method"] == "fasttext+markers"


def test_exclusive_filipino_marker_can_override_a_cebuano_label():
    detection = detect_language(
        "Saan ang opisina para sa building permit?",
        "fil",
        FakeModel(("__label__ceb", 0.80), ("__label__tl", 0.10)),
    )

    assert detection["language"] == "fil"
    assert detection["method"] == "fasttext+markers"


def test_single_philippine_marker_can_override_a_confident_english_label():
    detection = detect_language(
        "Asa mahimo ang tricycle permit?", "en", FakeModel(("__label__en", 0.88))
    )

    assert detection["language"] == "ceb"
    assert detection["method"] == "fasttext+markers"


def test_near_certain_model_output_is_not_overridden_by_markers():
    detection = detect_language(
        "Unsa ang bayad sa permit?",
        "en",
        FakeModel(("__label__tl", 0.98), ("__label__ceb", 0.01)),
    )

    assert detection["language"] == "fil"
    assert detection["method"] == "fasttext"


def test_existing_language_thresholds_are_unchanged():
    config = detection_config_from_env()

    assert config.min_confidence == 0.65
    assert config.short_words == 3
    assert config.ceb_fil_margin == 0.20
    assert config.marker_bonus == 0.15
    assert config.strong_markers == 2
    assert config.marker_confidence_ceiling == 0.95
    assert config.conversation_short_words == 6


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("pilay bayad mmo kuha og sanitary permit?", "ceb"),
        ("aha ko need mo punta?", "ceb"),
        ("asa ko moadto?", "ceb"),
        ("magkano po ang sanitary permit?", "fil"),
        ("saan po ako pupunta?", "fil"),
        ("how much is the sanitary permit?", "en"),
        ("sanitary permit fee", "en"),
        ("unsa ang requirements sa sanitary permit?", "ceb"),
        ("ano ang requirements ng sanitary permit?", "fil"),
        ("how much ang sanitary permit?", "ceb"),
    ],
)
def test_informal_content_words_decide_language(question, expected):
    detection = detect_language(question, "en", FakeModel(("__label__en", 0.72)))

    assert detection["language"] == expected


def test_short_followup_prefers_previous_language():
    detection = detect_language(
        "pila?",
        "en",
        FakeModel(("__label__en", 0.88)),
        previous_language="ceb",
    )

    assert detection["language"] == "ceb"
    assert detection["method"] == "previous_turn"


AMBIGUOUS_INPUTS = [
    "where and tag pila?",
    "where and",
    "tag pila",
    "and",
    "?",
    "pila",
    "kuha og",
    "sanitary permit",
    "?!?!",
    "haha haha haha",
    "zzz " * 200,
]


@pytest.mark.parametrize("text", AMBIGUOUS_INPUTS)
def test_ambiguous_inputs_return_a_language_without_previous_context(text):
    detection = detect_language(text, "en", FakeModel(("__label__en", 0.72)))

    assert detection["language"] in ("ceb", "fil", "en")
    assert isinstance(detection["confidence"], float)


@pytest.mark.parametrize("text", AMBIGUOUS_INPUTS)
def test_ambiguous_inputs_return_a_language_with_previous_context(text):
    detection = detect_language(
        text,
        "en",
        FakeModel(("__label__ceb", 0.72)),
        previous_language="fil",
    )

    assert detection["language"] in ("ceb", "fil", "en")
    assert isinstance(detection["confidence"], float)


class FakeTopicEmbedder:
    def embed(self, query):
        lowered = query.casefold()
        if "bayad" in lowered:
            return [1.0, 0.0, 0.0, 0.0, 0.0]
        if "unsay palit" in lowered:
            return [1.0, 0.0, 0.0, 0.0, 0.0]
        return [0.0, 0.0, 0.0, 0.0, 0.0]

    def embed_many(self, queries):
        return [self.embed(query) for query in queries]


@pytest.mark.parametrize(
    ("question", "language", "expected"),
    [
        ("pilay bayad mmo kuha og sanitary permit?", "ceb", ["fees"]),
        ("aha ko need mo punta?", "ceb", ["office"]),
        ("pila ug unsa kadugay?", "ceb", ["fees", "processing_time"]),
        ("sanitary permit", "en", []),
        ("tell me about sanitary permit", "en", []),
    ],
)
def test_topic_rules(question, language, expected):
    reset_topic_descriptor_cache()
    embedder = FakeTopicEmbedder()

    detected = detect_requested_topics(question, language, embedder)

    assert detected == expected


def test_topic_embedding_fallback_only_accepts_clear_match():
    reset_topic_descriptor_cache()
    embedder = FakeTopicEmbedder()

    detected = detect_focus_fields(["unsay palit?"], "ceb", embedder)

    assert detected == ["fees"]


def test_topic_defaults_are_unchanged():
    config = topic_config_from_env()

    assert config.min_similarity == 0.55
    assert config.margin == 0.05
