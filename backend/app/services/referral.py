from app.services.constants import Language

# TODO: move this default referral to admin-managed settings and verify the details with the city.

DEFAULT_REFERRAL = {
    "office_name": "Dapitan City Government information desk",
    "location": "Dapitan City, Zamboanga del Norte",
    "guidance": {
        "en": "Ask the city government information desk which office handles your concern.",
        "fil": "Magtanong sa information desk ng lungsod kung aling tanggapan ang humahawak sa iyong kahingian.",
        "ceb": "Pangutan-a ang information desk sa siyudad kung asa nga opisina ang nagdumala sa imong kahingian.",
    },
    "directory_url": "https://dapitancity.gov.ph",
    "contact_url": "https://dapitancity.gov.ph",
}

LANGS: tuple[Language, ...] = ("en", "fil", "ceb")


def _valid_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    trimmed = value.strip()
    if trimmed.startswith("http://") or trimmed.startswith("https://"):
        return trimmed
    return None


def _localized(value: object, language: Language) -> str:
    if isinstance(value, dict):
        for key in (language, "en"):
            item = value.get(key)
            if isinstance(item, str) and item.strip():
                return item
    if isinstance(value, str) and value.strip():
        return value
    return DEFAULT_REFERRAL["guidance"][language]


def build_referral(service: dict | None) -> dict:
    service = service or {}
    stored_guidance = service.get("referral_guidance_i18n")
    if not isinstance(stored_guidance, dict):
        stored_guidance = {}

    office = service.get("referral_office_name")
    has_service_referral = isinstance(office, str) and bool(office.strip())
    office_name = office.strip() if has_service_referral else DEFAULT_REFERRAL["office_name"]

    location = service.get("referral_location")
    if not isinstance(location, str) or not location.strip():
        location = DEFAULT_REFERRAL["location"]

    guidance = {
        language: _localized(stored_guidance.get(language), language)
        if stored_guidance
        else DEFAULT_REFERRAL["guidance"][language]
        for language in LANGS
    }

    directory_value = service.get("referral_directory_url")
    contact_value = service.get("referral_contact_url")
    directory_url = _valid_url(DEFAULT_REFERRAL["directory_url"]) if directory_value is None else _valid_url(directory_value)
    contact_url = _valid_url(DEFAULT_REFERRAL["contact_url"]) if contact_value is None else _valid_url(contact_value)
    links = []
    if directory_url:
        links.append({"key": "directory", "url": directory_url})
    if contact_url:
        links.append({"key": "contact", "url": contact_url})

    return {
        "office_name": office_name,
        "location": location.strip(),
        "guidance": guidance,
        "links": links,
        "is_default": not has_service_referral,
    }


def build_compact_referral(referral: dict) -> dict:
    return {
        "office_name": str(referral.get("office_name") or ""),
        "links": list(referral.get("links") or []),
    }
