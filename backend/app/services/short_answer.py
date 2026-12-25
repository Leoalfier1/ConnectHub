from collections.abc import Iterable

from app.services.constants import Language
from app.services.limitation_text import TOPIC_LABELS
from app.services.topic import TOPIC_ORDER

SUPPORTED_FIELDS = frozenset(TOPIC_ORDER)

SHORT_ANSWER_TEMPLATES = {
    "en": {
        "fees": "The {service} fee is {value}{note_suffix}.",
        "processing_time": "{service} takes {value}.",
        "office": "Go to {office_name}{location_suffix}.",
        "requirements": "You need: {items}.",
        "conditions": "Conditions: {value}.",
    },
    "fil": {
        "fees": "Ang bayad sa {service} ay {value}{note_suffix}.",
        "processing_time": "Ang {service} ay inaabot ng {value}.",
        "office": "Pumunta sa {office_name}{location_suffix}.",
        "requirements": "Kailangan mo ng: {items}.",
        "conditions": "Mga kondisyon: {value}.",
    },
    "ceb": {
        "fees": "Ang bayad sa {service} kay {value}{note_suffix}.",
        "processing_time": "Ang {service} molungtad og {value}.",
        "office": "Adto sa {office_name}{location_suffix}.",
        "requirements": "Kinahanglan nimo: {items}.",
        "conditions": "Mga kondisyon: {value}.",
    },
}

BARE_SERVICE_TEMPLATES = {
    "en": "What would you like to know about the {service}?",
    "fil": "Ano ang gusto mong malaman tungkol sa {service}?",
    "ceb": "Unsa ang gusto nimong mahibal-an bahin sa {service}?",
}

GENERIC_PROMPT_TEMPLATES = {
    "en": "What would you like to know about the service?",
    "fil": "Ano ang gusto mong malaman tungkol sa serbisyo?",
    "ceb": "Unsa ang gusto nimong mahibal-an bahin sa serbisyo?",
}

GENERIC_SERVICE_LABELS = {
    "en": "this service",
    "fil": "serbisyong ito",
    "ceb": "kining serbisyo",
}

SHORT_NOTICE_TEMPLATES = {
    "en": "We could not confirm the {topic} for {service} from approved sources.",
    "fil": "Hindi namin nakumpirma ang {topic} para sa {service} mula sa mga aprubadong pinagkukunan.",
    "ceb": "Wala namo makumpirma ang {topic} para sa {service} gikan sa giaprobahang mga tinubdan.",
}


def _clean(value: object) -> str:
    return str(value).strip() if value is not None else ""


def _clean_value(value: object) -> str:
    return _clean(value).rstrip(".").strip()


def _raw_fields(focus_fields: object, result: dict) -> list[str]:
    raw: object = focus_fields
    if not raw:
        raw = result.get("focus_fields")
    if isinstance(raw, str):
        candidates: Iterable[object] = [raw]
    elif isinstance(raw, (list, tuple, set)):
        candidates = raw
    else:
        candidates = []
    return [_clean(field) for field in candidates if _clean(field)]


def _normalize_fields(focus_fields: object, result: dict) -> list[str]:
    fields = _raw_fields(focus_fields, result)
    return [field for field in TOPIC_ORDER if field in fields and field in SUPPORTED_FIELDS]


def _supported_fields(result: dict, fields: list[str]) -> list[str]:
    checking_summary = result.get("checking_summary")
    assessment = checking_summary.get("assessment") if isinstance(checking_summary, dict) else None
    if not isinstance(assessment, list):
        return fields
    supported: list[str] = []
    for field in fields:
        matches = [
            item
            for item in assessment
            if isinstance(item, dict) and str(item.get("field")) == field
        ]
        if not matches or any(str(item.get("status")) == "supported" for item in matches):
            supported.append(field)
    return supported


def _source_title(result: dict, field: str) -> str:
    checking_summary = result.get("checking_summary")
    assessment = checking_summary.get("assessment") if isinstance(checking_summary, dict) else None
    if isinstance(assessment, list):
        for item in assessment:
            if (
                isinstance(item, dict)
                and str(item.get("field")) == field
                and _clean(item.get("source_title"))
            ):
                return _clean(item.get("source_title"))
    sources = result.get("sources")
    if isinstance(sources, list) and sources:
        first = sources[0]
        if isinstance(first, dict):
            return _clean(first.get("title"))
    return ""


def _service_title(result: dict) -> str:
    service = result.get("service")
    if not isinstance(service, dict):
        return ""
    return _clean(service.get("title")) or _clean(service.get("name"))


def _sentence_for_field(result: dict, field: str, lang: str, service: str) -> str | None:
    answer = result.get("answer")
    if not isinstance(answer, dict):
        return None
    values: dict[str, str] = {"service": service}
    if field == "fees":
        fees = answer.get("fees")
        if not isinstance(fees, dict):
            return None
        amount = _clean_value(fees.get("amount"))
        note = _clean_value(fees.get("note"))
        if not amount:
            return None
        values["value"] = amount
        values["note_suffix"] = f" ({note})" if note else ""
    elif field == "processing_time":
        value = _clean_value(answer.get("processing_time"))
        if not value:
            return None
        values["value"] = value
    elif field == "office":
        office = answer.get("office")
        if not isinstance(office, dict):
            return None
        office_name = _clean_value(office.get("name"))
        location = _clean_value(office.get("location"))
        if not office_name:
            return None
        values["office_name"] = office_name
        values["location_suffix"] = f", {location}" if location else ""
    elif field == "requirements":
        items = answer.get("requirements")
        if not isinstance(items, list):
            return None
        cleaned = [_clean_value(item) for item in items]
        cleaned = [item for item in cleaned if item]
        if not cleaned:
            return None
        values["items"] = "; ".join(cleaned)
    elif field == "conditions":
        value = _clean_value(answer.get("conditions"))
        if not value:
            return None
        values["value"] = value
    else:
        return None
    return SHORT_ANSWER_TEMPLATES[lang][field].format(**values)


def build_short_answer(result: dict, focus_fields: object, language: Language | str) -> dict | None:
    lang = str(language)
    if lang not in SHORT_ANSWER_TEMPLATES:
        return None
    raw_fields = _raw_fields(focus_fields, result)
    fields = _normalize_fields(focus_fields, result)
    if raw_fields and not fields:
        return None
    fields = _supported_fields(result, fields)
    service = _service_title(result)
    if not fields:
        if result.get("status") == "sufficient" and service:
            text = BARE_SERVICE_TEMPLATES[lang].format(service=service)
        else:
            text = GENERIC_PROMPT_TEMPLATES[lang]
        return {
            "text": text,
            "field": "",
            "fields": [],
            "source_title": "",
        }
    if not service:
        return None
    sentences = [
        sentence
        for sentence in (_sentence_for_field(result, field, lang, service) for field in fields)
        if sentence
    ]
    if not sentences:
        return None
    return {
        "text": " ".join(sentences),
        "field": fields[0],
        "fields": fields,
        "source_title": _source_title(result, fields[0]),
    }


def _join_topics(labels: list[str], lang: str) -> str:
    if len(labels) == 1:
        return labels[0]
    conjunction = {"en": "and", "fil": "at", "ceb": "ug"}.get(lang, "and")
    return f"{', '.join(labels[:-1])} {conjunction} {labels[-1]}"


def build_short_notice(result: dict, focus_fields: object, language: Language | str) -> str | None:
    lang = str(language)
    if lang not in SHORT_NOTICE_TEMPLATES:
        return None
    fields = _normalize_fields(focus_fields, result)
    if _raw_fields(focus_fields, result) and not fields:
        return None
    service = _service_title(result) or GENERIC_SERVICE_LABELS[lang]
    if not fields:
        return BARE_SERVICE_TEMPLATES[lang].format(service=service) if _service_title(result) else GENERIC_PROMPT_TEMPLATES[lang]
    labels = [TOPIC_LABELS[lang].get(field, field) for field in fields]
    return SHORT_NOTICE_TEMPLATES[lang].format(
        topic=_join_topics(labels, lang),
        service=service,
    )
