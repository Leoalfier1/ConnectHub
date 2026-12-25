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
        "not_approved": "No answer is provided because the source is not approved.",
        "not_published": "No answer is provided because the approved source is not published yet.",
        "missing_fields": "No answer is provided because the evidence is not enough.",
        "expired_source": "No answer is provided because the evidence is no longer current.",
        "no_service_match": "No answer is provided because we could not match the service.",
        "retrieval_unavailable": "No answer is provided because evidence retrieval is temporarily unavailable.",
        "topic_not_covered": "No answer is provided because this topic is not covered by approved sources.",
    },
    "fil": {
        "no_approved_documents": "Walang maibibigay na sagot dahil kulang ang ebidensya.",
        "not_approved": "Walang maibibigay na sagot dahil hindi aprubado ang pinagkukunan.",
        "not_published": "Walang maibibigay na sagot dahil hindi pa na-publish ang aprubadong pinagkukunan.",
        "missing_fields": "Walang maibibigay na sagot dahil kulang ang ebidensya.",
        "expired_source": "Walang maibibigay na sagot dahil hindi na kasalukuyan ang ebidensya.",
        "no_service_match": "Walang maibibigay na sagot dahil hindi natugma ang serbisyo.",
        "retrieval_unavailable": "Walang maibibigay na sagot dahil pansamantalang hindi available ang pagkuha ng ebidensya.",
        "topic_not_covered": "Walang maibibigay na sagot dahil ang paksang ito ay hindi sakop ng mga aprubadong pinagkukunan.",
    },
    "ceb": {
        "no_approved_documents": "Walay tubag nga ihatag kay kulang ang ebidensya.",
        "not_approved": "Walay tubag nga ihatag kay dili giaprobahan ang tinubdan.",
        "not_published": "Walay tubag nga ihatag kay dili pa na-publish ang giaprobahang tinubdan.",
        "missing_fields": "Walay tubag nga ihatag kay kulang ang ebidensya.",
        "expired_source": "Walay tubag nga ihatag kay dili na kasamtangan ang ebidensya.",
        "no_service_match": "Walay tubag nga ihatag kay wala masabti ang serbisyo.",
        "retrieval_unavailable": "Walay tubag nga ihatag kay pansamtang dili magamit ang pagkuha sa ebidensya.",
        "topic_not_covered": "Walay tubag nga ihatag kay kini nga hilisgotan wala maapil sa giaprobahang mga tinubdan.",
    },
}

EXPLANATIONS = {
    "en": {
        "no_approved_documents": "We could not verify {phrase} from approved sources. We do not guess.",
        "not_approved": "The source has not been approved for public use, so {phrase} could not be confirmed. We do not guess.",
        "not_published": "The approved source has not been published yet, so {phrase} could not be confirmed. We do not guess.",
        "missing_fields": "We could not verify {phrase} from approved sources. We do not guess.",
        "expired_source": "The approved source is no longer within its validity period, so {phrase} could not be confirmed. We do not guess.",
        "no_service_match": "We could not tell which approved government service your question is about, or it is not yet covered by approved sources. Try rephrasing your question or check official sources.",
        "retrieval_unavailable": "We could not retrieve the approved sources needed to verify {phrase} because the evidence service is temporarily unavailable. Please try again later.",
        "topic_not_covered": "This topic is not covered by approved sources, so {phrase} could not be confirmed. We do not guess.",
    },
    "fil": {
        "no_approved_documents": "Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan. Hindi kami maghuhula.",
        "not_approved": "Hindi pa aprubado ang pinagkukunan para sa publiko, kaya hindi nakumpirma ang {phrase}. Hindi kami maghuhula.",
        "not_published": "Hindi pa na-publish ang aprubadong pinagkukunan, kaya hindi nakumpirma ang {phrase}. Hindi kami maghuhula.",
        "missing_fields": "Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan. Hindi kami maghuhula.",
        "expired_source": "Ang aprubadong pinagkukunan ay wala na sa panahon ng bisa nito, kaya hindi nakumpirma ang {phrase}. Hindi kami maghuhula.",
        "no_service_match": "Hindi namin matukoy kung aling aprubadong serbisyo ng pamahalaan ang tinutukoy ng iyong tanong, o hindi pa ito sakop ng mga aprubadong pinagkukunan. Subukang muling sabihin ang tanong o tingnan ang mga opisyal na pinagkukunan.",
        "retrieval_unavailable": "Hindi namin makuha ang mga aprubadong pinagkukunan para sa {phrase} dahil pansamantalang hindi available ang serbisyo ng ebidensya. Pakisubukan muli mamaya.",
        "topic_not_covered": "Ang paksang ito ay hindi sakop ng mga aprubadong pinagkukunan, kaya hindi nakumpirma ang {phrase}. Hindi kami maghuhula.",
    },
    "ceb": {
        "no_approved_documents": "Wala namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan. Dili kami motagna.",
        "not_approved": "Dili pa giaprobahan ang tinubdan alang sa publiko, busa dili makumpirma ang {phrase}. Dili kami motagna.",
        "not_published": "Dili pa na-publish ang giaprobahang tinubdan, busa dili makumpirma ang {phrase}. Dili kami motagna.",
        "missing_fields": "Wala namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan. Dili kami motagna.",
        "expired_source": "Ang giaprobahang tinubdan wala na sa panahon sa pagkabalido niini, busa dili makumpirma ang {phrase}. Dili kami motagna.",
        "no_service_match": "Dili namo masabti kung unsang giaprobahang serbisyo sa gobyerno ang imong pangutana, o wala pa kini maapil sa giaprobahang mga tinubdan. Sulayi pag-usab ang pangutana o susiha ang mga opisyal nga tinubdan.",
        "retrieval_unavailable": "Dili namo makuha ang giaprobahang mga tinubdan alang sa {phrase} kay pansamtang dili magamit ang serbisyo sa ebidensya. Palihug sulayi pag-usab sa ulahi.",
        "topic_not_covered": "Kini nga hilisgotan wala maapil sa giaprobahang mga tinubdan, busa dili makumpirma ang {phrase}. Dili kami motagna.",
    },
}

SUMMARIES = {
    "en": {
        "no_approved_documents": "No answer is provided. We could not verify {phrase} from approved sources.",
        "not_approved": "No answer is provided. The source has not been approved for public use, so {phrase} could not be confirmed.",
        "not_published": "No answer is provided. The approved source has not been published yet, so {phrase} could not be confirmed.",
        "missing_fields": "No answer is provided. We could not verify {phrase} from approved sources.",
        "expired_source": "No answer is provided. The approved source is no longer within its validity period, so {phrase} could not be confirmed.",
        "no_service_match": "No answer is provided. We could not match your question to an approved government service.",
        "retrieval_unavailable": "No answer is provided. Evidence retrieval is temporarily unavailable.",
        "topic_not_covered": "No answer is provided. This topic is not covered by approved sources.",
    },
    "fil": {
        "no_approved_documents": "Walang ibinibigay na sagot. Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan.",
        "not_approved": "Walang ibinibigay na sagot. Hindi pa aprubado ang pinagkukunan para sa publiko, kaya hindi nakumpirma ang {phrase}.",
        "not_published": "Walang ibinibigay na sagot. Hindi pa na-publish ang aprubadong pinagkukunan, kaya hindi nakumpirma ang {phrase}.",
        "missing_fields": "Walang ibinibigay na sagot. Hindi namin nakumpirma ang {phrase} mula sa mga aprubadong pinagkukunan.",
        "expired_source": "Walang ibinibigay na sagot. Ang aprubadong pinagkukunan ay wala na sa panahon ng bisa nito, kaya hindi nakumpirma ang {phrase}.",
        "no_service_match": "Walang ibinibigay na sagot. Hindi namin natugma ang iyong tanong sa isang aprubadong serbisyo ng pamahalaan.",
        "retrieval_unavailable": "Walang ibinibigay na sagot. Pansamantalang hindi available ang pagkuha ng ebidensya.",
        "topic_not_covered": "Walang ibinibigay na sagot. Ang paksang ito ay hindi sakop ng mga aprubadong pinagkukunan.",
    },
    "ceb": {
        "no_approved_documents": "Walay tubag nga ihatag. Dili namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan.",
        "not_approved": "Walay tubag nga ihatag. Dili pa giaprobahan ang tinubdan alang sa publiko, busa dili makumpirma ang {phrase}.",
        "not_published": "Walay tubag nga ihatag. Dili pa na-publish ang giaprobahang tinubdan, busa dili makumpirma ang {phrase}.",
        "missing_fields": "Walay tubag nga ihatag. Dili namo makumpirma ang {phrase} gikan sa giaprobahang mga tinubdan.",
        "expired_source": "Walay tubag nga ihatag. Ang giaprobahang tinubdan wala na sa panahon sa pagkabalido niini, busa dili makumpirma ang {phrase}.",
        "no_service_match": "Walay tubag nga ihatag. Dili namo napares ang imong pangutana sa usa ka giaprobahang serbisyo sa gobyerno.",
        "retrieval_unavailable": "Walay tubag nga ihatag. Pansamtang dili magamit ang pagkuha sa ebidensya.",
        "topic_not_covered": "Walay tubag nga ihatag. Kini nga hilisgotan wala maapil sa giaprobahang mga tinubdan.",
    },
}


def _reason_key(reason_code: str) -> str:
    if reason_code in (
        "no_approved_documents",
        "not_approved",
        "not_published",
        "missing_fields",
        "expired_source",
        "no_service_match",
        "retrieval_unavailable",
        "topic_not_covered",
    ):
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
