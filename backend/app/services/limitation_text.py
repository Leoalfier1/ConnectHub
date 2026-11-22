# TODO: review all translations with a native speaker before evaluation.

from app.services.constants import Language
from app.services.topic import TOPIC_ORDER

LANGS: tuple[Language, ...] = ("en", "fil", "ceb")

TOPIC_LABELS = {
    "en": {
        "fees": "fee",
        "requirements": "requirements",
        "processing_time": "processing time",
        "office": "office",
        "conditions": "conditions",
        "generic": "information",
    },
    "fil": {
        "fees": "bayad",
        "requirements": "mga kinakailangan",
        "processing_time": "tagal ng proseso",
        "office": "tanggapan",
        "conditions": "mga kondisyon",
        "generic": "impormasyon",
    },
    "ceb": {
        "fees": "bayad",
        "requirements": "mga kinahanglanon",
        "processing_time": "gidugayon sa proseso",
        "office": "opisina",
        "conditions": "mga kondisyon",
        "generic": "impormasyon",
    },
}

HEADLINES = {
    "en": {
        "no_approved_documents": "No answer is provided because the evidence is not enough.",
        "missing_fields": "No answer is provided because the evidence is not enough.",
        "expired_source": "No answer is provided because the evidence is no longer current.",
        "no_service_match": "No answer is provided because we could not match the service.",
    },
    "fil": {
        "no_approved_documents": "Walang maibibigay na sagot dahil kulang ang ebidensya.",
        "missing_fields": "Walang maibibigay na sagot dahil kulang ang ebidensya.",
        "expired_source": "Walang maibibigay na sagot dahil hindi na kasalukuyan ang ebidensya.",
        "no_service_match": "Walang maibibigay na sagot dahil hindi natugma ang serbisyo.",
    },
    "ceb": {
        "no_approved_documents": "Walay tubag nga ihatag kay kulang ang ebidensya.",
        "missing_fields": "Walay tubag nga ihatag kay kulang ang ebidensya.",
        "expired_source": "Walay tubag nga ihatag kay dili na kasamtangan ang ebidensya.",
        "no_service_match": "Walay tubag nga ihatag kay wala masabti ang serbisyo.",
    },
}

EXPLANATIONS = {
    "en": {
        "no_approved_documents": "We could not verify {phrase} from approved sources. We do not guess.",
        "missing_fields": "We could not verify {phrase} from approved sources. We do not guess.",
        "expired_source": "The approved source is no longer within its validity period, so {phrase} could not be confirmed. We do not guess.",
        "no_service_match": "We could not tell which approved government service your question is about, or it is not yet covered by approved sources. Try rephrasing your question or check official sources.",
    },
    "fil": {
        "no_approved_documents": "Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan. Hindi kami maghuhula.",
        "missing_fields": "Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan. Hindi kami maghuhula.",
        "expired_source": "Ang aprubadong pinagkukunan ay wala na sa panahon ng bisa nito, kaya hindi nakumpirma ang {phrase}. Hindi kami maghuhula.",
        "no_service_match": "Hindi namin matukoy kung aling aprubadong serbisyo ng pamahalaan ang tinutukoy ng iyong tanong, o hindi pa ito sakop ng mga aprubadong pinagkukunan. Subukang muling sabihin ang tanong o tingnan ang mga opisyal na pinagkukunan.",
    },
    "ceb": {
        "no_approved_documents": "Wala namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan. Dili kami motagna.",
        "missing_fields": "Wala namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan. Dili kami motagna.",
        "expired_source": "Ang giaprobahang tinubdan wala na sa panahon sa pagkabalido niini, busa dili makumpirma ang {phrase}. Dili kami motagna.",
        "no_service_match": "Dili namo masabti kung unsang giaprobahang serbisyo sa gobyerno ang imong pangutana, o wala pa kini maapil sa giaprobahang mga tinubdan. Sulayi pag-usab ang pangutana o susiha ang mga opisyal nga tinubdan.",
    },
}

SUMMARIES = {
    "en": {
        "no_approved_documents": "No answer is provided. We could not verify {phrase} from approved sources.",
        "missing_fields": "No answer is provided. We could not verify {phrase} from approved sources.",
        "expired_source": "No answer is provided. The approved source is no longer within its validity period, so {phrase} could not be confirmed.",
        "no_service_match": "No answer is provided. We could not match your question to an approved government service.",
    },
    "fil": {
        "no_approved_documents": "Walang ibinibigay na sagot. Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan.",
        "missing_fields": "Walang ibinibigay na sagot. Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan.",
        "expired_source": "Walang ibinibigay na sagot. Ang aprubadong pinagkukunan ay wala na sa panahon ng bisa nito, kaya hindi nakumpirma ang {phrase}.",
        "no_service_match": "Walang ibinibigay na sagot. Hindi namin natugma ang iyong tanong sa isang aprubadong serbisyo ng pamahalaan.",
    },
    "ceb": {
        "no_approved_documents": "Walay tubag nga ihatag. Dili namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan.",
        "missing_fields": "Walay tubag nga ihatag. Dili namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan.",
        "expired_source": "Walay tubag nga ihatag. Ang giaprobahang tinubdan wala na sa panahon sa pagkabalido niini, busa dili makumpirma ang {phrase}.",
        "no_service_match": "Walay tubag nga ihatag. Dili namo napares ang imong pangutana sa usa ka giaprobahang serbisyo sa gobyerno.",
    },
}


def _reason_key(reason_code: str) -> str:
    if reason_code in ("no_approved_documents", "missing_fields", "expired_source", "no_service_match"):
        return reason_code
    return "no_service_match"


def _topic_key(requested_topics: list[str]) -> str:
    topics = [topic for topic in TOPIC_ORDER if topic in requested_topics]
    if len(topics) != 1:
        return "generic"
    return topics[0]


def _phrase(language: Language, requested_topics: list[str], subject: str | None) -> str:
    label = TOPIC_LABELS[language][_topic_key(requested_topics)]
    qualifier = {"en": "the current", "fil": "kasalukuyang", "ceb": "kasamtangang"}[language]
    if language == "en":
        return f"{qualifier} {label}" if not subject else f"{qualifier} {label} for {subject}"
    return f"{qualifier} {label}" if not subject else f"{qualifier} {label} sa {subject}"


def build_limitation_texts(
    reason_code: str,
    requested_topics: list[str],
    subject: str | None,
) -> dict[str, dict[str, str]]:
    reason = _reason_key(reason_code)
    result: dict[str, dict[str, str]] = {}
    for language in LANGS:
        phrase = _phrase(language, requested_topics, subject)
        result[language] = {
            "headline": HEADLINES[language][reason],
            "explanation": EXPLANATIONS[language][reason].format(phrase=phrase),
            "summary": SUMMARIES[language][reason].format(phrase=phrase),
        }
    return result
