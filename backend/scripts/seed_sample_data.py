import argparse

REQUIRED_FIELDS = ["requirements", "office", "fees", "processing_time", "conditions"]
AUDIT_SERVICE_NAMES = ("Barangay Clearance", "Sanitary Permit")
SERVICE_KEY_COLUMNS = "id, name, short_name, name_i18n, keywords, exclude_keywords"


def default_client():
    from app.db import supabase

    return supabase


def resolve_client(client=None):
    return client if client is not None else default_client()

# SAMPLE placeholder. Replace with the verified city office directory and contact page URLs.
REFERRAL_DIRECTORY_URL = "https://dapitancity.gov.ph"
REFERRAL_CONTACT_URL = "https://dapitancity.gov.ph"


def referral_data(office_name: str, guidance_i18n: dict[str, str]) -> dict:
    return {
        "referral_office_name": office_name,
        "referral_location": "Dapitan City, Zamboanga del Norte",
        "referral_guidance_i18n": guidance_i18n,
        "referral_directory_url": REFERRAL_DIRECTORY_URL,
        "referral_contact_url": REFERRAL_CONTACT_URL,
    }


SERVICES = [
    {
        "name": "Business Permit (New Application)",
        "name_i18n": {
            "en": "New business permit",
            "fil": "Bagong business permit",
            "ceb": "Bag-ong business permit",
        },
        "description": "Requirements for a new business permit in Dapitan City.",
        "office": "Licensing & Permits Division",
        "keywords": [
            "business permit",
            "new business permit",
            "permit sa negosyo",
            "bag-ong business permit",
            "bagong business permit",
            "mayor's permit",
        ],
        "exclude_keywords": ["renew", "renewal", "pag-renew", "pagre-renew"],
        "required_fields": REQUIRED_FIELDS,
        "portal_name": "Dapitan City eBOSS",
        "portal_url": "https://dapitancity.gov.ph",
        "portal_display_url": "dapitancity.gov.ph",
        "portal_description_i18n": {
            "en": "Use the official city portal to confirm current permit information.",
            "fil": "Gamitin ang opisyal na portal ng lungsod upang kumpirmahin ang kasalukuyang impormasyon sa permit.",
            "ceb": "Gamita ang opisyal nga portal sa siyudad aron makumpirma ang kasalukuyang impormasyon bahin sa permit.",
        },
        **referral_data(
            "Licensing & Permits Division",
            {
                "en": "Ask the Licensing & Permits Division about current permit requirements, fees and processing time.",
                "fil": "Magtanong sa Licensing & Permits Division tungkol sa kasalukuyang mga kinakailangan, bayad at tagal ng pagproseso ng permit.",
                "ceb": "Pangutan-a ang Licensing & Permits Division bahin sa kasamtangang mga kinahanglanon, bayad ug gidugayon sa pagproseso sa permit.",
            },
        ),
    },
    {
        "name": "PWD ID Renewal",
        "name_i18n": {
            "en": "PWD ID renewal",
            "fil": "Pag-renew ng PWD ID",
            "ceb": "Pag-renew sa PWD ID",
        },
        "short_name": "PWD ID",
        "description": "Renewal requirements for a Person with Disability ID in Dapitan City (prototype sample).",
        "office": "CSWDO",
        "is_demo": False,
        "keywords": [
            "pwd id",
            "pwd",
            "person with disability id",
            "pwd id renewal",
            "pwd renewal",
            "pag-renew ng pwd id",
            "pag-renew sa pwd id",
            "renewal ng pwd id",
            "id sa pwd",
        ],
        "exclude_keywords": ["new pwd id", "bagong pwd id", "bag-ong pwd id"],
        "required_fields": REQUIRED_FIELDS,
        "portal_name": "Dapitan City eBOSS",
        "portal_url": "https://dapitancity.gov.ph",
        "portal_display_url": "dapitancity.gov.ph",
        "portal_description_i18n": {
            "en": "Use the official city portal to confirm current PWD ID information.",
            "fil": "Gamitin ang opisyal na portal ng lungsod upang kumpirmahin ang kasalukuyang impormasyon sa PWD ID.",
            "ceb": "Gamita ang opisyal nga portal sa siyudad aron makumpirma ang kasalukuyang impormasyon bahin sa PWD ID.",
        },
        **referral_data(
            "City Social Welfare and Development Office (CSWDO)",
            {
                "ceb": "Pangutan-a ang CSWDO bahin sa kasamtangang renewal fee ug mga kinahanglanon.",
                "fil": "Magtanong sa CSWDO tungkol sa kasalukuyang renewal fee at mga kinakailangan.",
                "en": "Ask the CSWDO about the current PWD ID renewal fee and requirements.",
            },
        ),
    },
    {
        "name": "Barangay Clearance",
        "name_i18n": {
            "en": "Barangay clearance",
            "fil": "Barangay clearance",
            "ceb": "Clearance sa barangay",
        },
        "short_name": "Barangay Clearance",
        "description": "Requirements for a new barangay clearance in Dapitan City (prototype sample).",
        "office": "Barangay Affairs Office",
        "is_demo": False,
        "keywords": [
            "barangay clearance",
            "clearance sa barangay",
            "barangay clearance application",
            "barangay permit",
        ],
        "exclude_keywords": ["renew", "renewal", "pag-renew", "pagre-renew"],
        "required_fields": REQUIRED_FIELDS,
        "portal_name": "Dapitan City eBOSS",
        "portal_url": "https://dapitancity.gov.ph",
        "portal_display_url": "dapitancity.gov.ph",
        "portal_description_i18n": {
            "en": "Use the official city portal to confirm current barangay clearance information.",
            "fil": "Gamitin ang opisyal na portal ng lungsod upang kumpirmahin ang kasalukuyang impormasyon sa barangay clearance.",
            "ceb": "Gamita ang opisyal nga portal sa siyudad aron makumpirma ang kasalukuyang impormasyon bahin sa barangay clearance.",
        },
        **referral_data(
            "Barangay Affairs Office",
            {
                "ceb": "Pangutan-a ang Barangay Affairs Office bahin sa mga kinahanglanon ug bayad.",
                "fil": "Magtanong sa Barangay Affairs Office tungkol sa mga kinakailangan at bayad.",
                "en": "Ask the Barangay Affairs Office about the current requirements and fees.",
            },
        ),
    },
    {
        "name": "Sanitary Permit",
        "name_i18n": {
            "en": "Sanitary permit",
            "fil": "Permit sa kalinisan",
            "ceb": "Permit sa kahinlo",
        },
        "short_name": "Sanitary Permit",
        "description": "Requirements for a new sanitary permit in Dapitan City (prototype sample).",
        "office": "City Health Office",
        "is_demo": False,
        "keywords": [
            "sanitary permit",
            "permit sa kalinisan",
            "permit sa kahinlo",
            "sanitary permit application",
        ],
        "exclude_keywords": ["renew", "renewal", "pag-renew", "pagre-renew"],
        "required_fields": REQUIRED_FIELDS,
        "portal_name": "Dapitan City eBOSS",
        "portal_url": "https://dapitancity.gov.ph",
        "portal_display_url": "dapitancity.gov.ph",
        "portal_description_i18n": {
            "en": "Use the official city portal to confirm current sanitary permit information.",
            "fil": "Gamitin ang opisyal na portal ng lungsod upang kumpirmahin ang kasalukuyang impormasyon sa sanitary permit.",
            "ceb": "Gamita ang opisyal nga portal sa siyudad aron makumpirma ang kasalukuyang impormasyon bahin sa sanitary permit.",
        },
        **referral_data(
            "City Health Office",
            {
                "ceb": "Pangutan-a ang City Health Office bahin sa mga kinahanglanon, bayad ug gidugayon.",
                "fil": "Magtanong sa City Health Office tungkol sa mga kinakailangan, bayad at tagal ng pagproseso.",
                "en": "Ask the City Health Office about the current requirements, fees and processing time.",
            },
        ),
    },
]

DEMO_SERVICES = [
    {
        "name": "Demo: Missing Field",
        "name_i18n": {
            "en": "Demo: Missing Field",
            "fil": "Demo: Missing Field",
            "ceb": "Demo: Missing Field",
        },
        "description": "Demo service with an approved source that lacks the fees field.",
        "office": "Demo Office",
        "is_demo": True,
        "keywords": ["demo missing"],
        "exclude_keywords": [],
        "required_fields": REQUIRED_FIELDS,
        "portal_name": "Dapitan City eBOSS",
        "portal_url": "https://dapitancity.gov.ph",
        "portal_display_url": "dapitancity.gov.ph",
        "portal_description_i18n": {"en": "Demo portal."},
        **referral_data(
            "Dapitan City Government information desk",
            {
                "en": "Ask the city government information desk which office handles your concern.",
                "fil": "Magtanong sa information desk ng lungsod kung aling tanggapan ang humahawak sa iyong kahingian.",
                "ceb": "Pangutan-a ang information desk sa siyudad kung asa nga opisina ang nagdumala sa imong kahingian.",
            },
        ),
    },
    {
        "name": "Demo: Expired Source",
        "name_i18n": {
            "en": "Demo: Expired Source",
            "fil": "Demo: Expired Source",
            "ceb": "Demo: Expired Source",
        },
        "description": "Demo service whose only approved source has expired.",
        "office": "Demo Office",
        "is_demo": True,
        "keywords": ["demo expired"],
        "exclude_keywords": [],
        "required_fields": REQUIRED_FIELDS,
        "portal_name": "Dapitan City eBOSS",
        "portal_url": "https://dapitancity.gov.ph",
        "portal_display_url": "dapitancity.gov.ph",
        "portal_description_i18n": {"en": "Demo portal."},
        **referral_data(
            "Dapitan City Government information desk",
            {
                "en": "Ask the city government information desk which office handles your concern.",
                "fil": "Magtanong sa information desk ng lungsod kung aling tanggapan ang humahawak sa iyong kahingian.",
                "ceb": "Pangutan-a ang information desk sa siyudad kung asa nga opisina ang nagdumala sa imong kahingian.",
            },
        ),
    },
]

DOCUMENT = {
    "title": "Business Permit Applicant Guide",
    "doc_category": "applicant_guide",
    "doc_type": "pdf",
    "office": "Licensing & Permits Division",
    "status": "approved",
    "is_sample": True,
    "document_date": "2026-11-17",
    "effective_date": "2026-11-17",
    "validity_until": "2026-12-31",
    "description": "This sample document demonstrates evidence layout. It is not an issued city document.",
}

DEMO_DOCUMENTS = [
    {
        "title": "Demo Missing Field Guide",
        "doc_category": "service_guide",
        "doc_type": "pdf",
        "office": "Demo Office",
        "status": "approved",
        "is_sample": True,
        "effective_date": "2026-01-01",
        "validity_until": "2026-12-31",
        "description": "Demo document that intentionally omits the fees field.",
    },
    {
        "title": "Demo Expired Source Guide",
        "doc_category": "service_guide",
        "doc_type": "pdf",
        "office": "Demo Office",
        "status": "approved",
        "is_sample": True,
        "effective_date": "2024-01-01",
        "validity_until": "2025-01-31",
        "description": "Demo document that intentionally expired.",
    },
]

CHUNKS = [
    (
        "Overview",
        "Sample content: this guide illustrates how an approved business permit document would be structured.",
    ),
    (
        "Requirements",
        "Sample requirements: completed application form, business registration certificate, barangay clearance for the business location, and valid identification of the applicant.",
    ),
    (
        "Office, fees and processing time",
        "Sample office: Licensing & Permits Division, Dapitan City. Sample fee: ₱500 base fee. Sample processing time: 3 working days after documents are complete.",
    ),
    (
        "Conditions",
        "Sample conditions: for new sole proprietorships only; renewal follows a different process and other business types may need additional clearances.",
    ),
]

FIELDS = {
    "requirements": {
        "en": [
            "Completed application form",
            "Business registration certificate",
            "Barangay clearance",
            "Valid identification",
        ],
        "fil": [
            "Kumpletong application form",
            "Business registration certificate",
            "Barangay clearance para sa lokasyon ng negosyo",
            "Balidong ID ng aplikante",
        ],
        "ceb": [
            "Nakompleto nga application form",
            "Business registration certificate",
            "Barangay clearance sa lokasyon sa negosyo",
            "Balidong identification sa aplikante",
        ],
    },
    "office": {
        "*": {"name": "Licensing & Permits Division", "location": "Dapitan City"}
    },
    "fees": {
        "en": {"amount": "₱500", "note": "Example only; not an official rate"},
        "fil": {"amount": "₱500 sample na batayang bayad", "note": "Halimbawa lamang; hindi opisyal na halaga"},
        "ceb": {"amount": "₱500 sample base fee", "note": "Example only; not an official rate"},
    },
    "processing_time": {
        "en": "3 working days after complete submission",
        "fil": "3 araw ng trabaho matapos makumpleto ang mga dokumento (sample lamang).",
        "ceb": "3 ka adlaw sa trabaho human makompleto ang dokumento (sample lamang).",
    },
    "conditions": {
        "en": "New sole proprietorship only; renewal excluded.",
        "fil": "Para lamang sa bagong sole proprietorship. Iba ang proseso para sa renewal; maaaring mangailangan ng karagdagang clearance ang ibang negosyo.",
        "ceb": "Para lamang sa bag-ong sole proprietorship. Lahi ang proseso sa renewal; ang ubang negosyo mahimong manginahanglan og dugang clearance.",
    },
}

SECTION_BY_FIELD = {
    "requirements": "Requirements",
    "office": "Office, fees and processing time",
    "fees": "Office, fees and processing time",
    "processing_time": "Office, fees and processing time",
    "conditions": "Conditions",
}


def _normalized_name(value: object) -> str:
    return " ".join(str(value or "").casefold().split())


def _service_names(record: dict) -> set[str]:
    values = [record.get("name"), record.get("short_name")]
    translations = record.get("name_i18n")
    if isinstance(translations, dict):
        values.extend(translations.values())
    elif isinstance(translations, str):
        values.append(translations)
    return {name for value in values if (name := _normalized_name(value))}


def _service_rows(client) -> list[dict]:
    return list(
        client.table("services")
        .select(SERVICE_KEY_COLUMNS)
        .limit(1000)
        .execute()
        .data
        or []
    )


def _matching_service_rows(rows: list[dict], service: dict) -> list[dict]:
    wanted = _service_names(service)
    return [row for row in rows if _service_names(row) & wanted]


def print_service_exclude_keywords(client, label: str) -> None:
    rows = _service_rows(client)
    for name in AUDIT_SERVICE_NAMES:
        matches = _matching_service_rows(rows, {"name": name})
        found = [row.get("exclude_keywords") for row in matches]
        print(f"{label}: {name} exclude_keywords={found if found else 'NOT FOUND'}")


def seed_services(client) -> list[str]:
    rows = _service_rows(client)
    service_ids: list[str] = []
    for service in SERVICES:
        matches = _matching_service_rows(rows, service)
        if matches:
            for row in matches:
                client.table("services").update(
                    {
                        "keywords": service["keywords"],
                        "exclude_keywords": service["exclude_keywords"],
                    }
                ).eq("id", row["id"]).execute()
                row["keywords"] = service["keywords"]
                row["exclude_keywords"] = service["exclude_keywords"]
            service_ids.append(str(matches[0]["id"]))
            continue
        created = client.table("services").insert(service).execute().data
        service_ids.append(str(created[0]["id"]))
        rows.extend(created)
    return service_ids


def get_or_create(table: str, match: dict, payload: dict, client=None) -> str:
    client = resolve_client(client)
    existing = client.table(table).select("id").match(match).limit(1).execute().data
    if existing:
        record_id = existing[0]["id"]
        update = dict(payload)
        if table == "documents":
            update.pop("status", None)
            update.pop("published_at", None)
        client.table(table).update(update).eq("id", record_id).execute()
        return str(record_id)
    created = client.table(table).insert(payload).execute().data
    return str(created[0]["id"])


def seed_document_fields(
    document_id: str,
    service_id: str,
    chunk_ids: dict[str, str],
    fields: dict,
    client=None,
) -> None:
    for field_key, value in fields.items():
        get_or_create(
            "document_fields",
            {"document_id": document_id, "field_key": field_key},
            {
                "document_id": document_id,
                "service_id": service_id,
                "field_key": field_key,
                "value": value,
                "evidence_chunk_id": chunk_ids[SECTION_BY_FIELD[field_key]],
            },
            client=client,
        )


def seed_demo_service(service: dict, document: dict, fields: dict, client=None) -> None:
    client = resolve_client(client)
    service_id = get_or_create("services", {"name": service["name"]}, service, client=client)
    document_payload = dict(document)
    document_payload["service_id"] = service_id
    document_id = get_or_create("documents", {"title": document["title"]}, document_payload, client=client)

    # TODO: embeddings are created later by the ingestion pipeline.
    chunk_id = get_or_create(
        "chunks",
        {"document_id": document_id, "position": 1},
        {
            "document_id": document_id,
            "section": "Demo evidence",
            "content": "Demo evidence content for limitation notice testing.",
            "position": 1,
        },
        client=client,
    )
    seed_document_fields(
        document_id,
        service_id,
        {section: chunk_id for section in SECTION_BY_FIELD.values()},
        fields,
        client=client,
    )


def main(with_limitation_demos: bool = False, client=None) -> None:
    client = resolve_client(client)
    print_service_exclude_keywords(client, "Before")

    service_ids = seed_services(client)

    print_service_exclude_keywords(client, "After")

    document_payload = dict(DOCUMENT)
    document_payload["service_id"] = service_ids[0]
    document_id = get_or_create("documents", {"title": DOCUMENT["title"]}, document_payload, client=client)

    chunk_ids: dict[str, str] = {}
    # TODO: embeddings are created later by the ingestion pipeline.
    for position, (section, content) in enumerate(CHUNKS, start=1):
        chunk_id = get_or_create(
            "chunks",
            {"document_id": document_id, "position": position},
            {
                "document_id": document_id,
                "section": section,
                "content": content,
                "position": position,
            },
            client=client,
        )
        chunk_ids[section] = chunk_id

    seed_document_fields(document_id, service_ids[0], chunk_ids, FIELDS, client=client)

    demo_count = 0
    if with_limitation_demos:
        missing_fields = {key: value for key, value in FIELDS.items() if key != "fees"}
        for service, document, fields in zip(
            DEMO_SERVICES,
            DEMO_DOCUMENTS,
            [missing_fields, FIELDS],
        ):
            seed_demo_service(service, document, fields, client=client)
            demo_count += 1

    print(
        f"Seeded {len(service_ids)} services, 1 document, "
        f"{len(CHUNKS)} chunks, {len(FIELDS)} document fields."
    )
    if demo_count:
        print(f"Seeded {demo_count} limitation demo services.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-limitation-demos", action="store_true")
    arguments = parser.parse_args()
    main(with_limitation_demos=arguments.with_limitation_demos)
