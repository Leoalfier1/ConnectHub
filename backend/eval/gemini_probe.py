from app.sarec import mapping


def safe_text(value: object, api_key: str) -> str:
    text = str(value or "").replace(api_key, "[REDACTED]")
    return " ".join(text.split())[:500]


def error_message(exc: Exception, api_key: str) -> str:
    message = getattr(exc, "message", None) or str(exc)
    return safe_text(message, api_key)


def main() -> None:
    llm = mapping.GeminiLLM()
    settings = llm._settings()
    if settings is None:
        print(f"unavailable reason={llm.skip_reason}")
        return
    api_key, model, timeout_ms = settings
    print(f"model={safe_text(model, api_key)}")

    from google import genai
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms),
    )
    beta_client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=timeout_ms, api_version="v1beta"),
    )
    schema = mapping._gemini_schema(mapping._schema(["svc-1"]))
    prompt = mapping._prompt(
        "probe",
        "en",
        [{"id": "svc-1", "name": "Probe service", "description": "Probe", "keywords": ["probe"]}],
    )
    system_instruction = types.Content(
        role="system",
        parts=[types.Part.from_text(text="Return compact JSON only.")],
    )
    variants = [
        ("plain_text", client, types.GenerateContentConfig(temperature=0)),
        (
            "plain_text_with_system",
            client,
            types.GenerateContentConfig(temperature=0, system_instruction=system_instruction),
        ),
        (
            "json_schema",
            client,
            types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0,
            ),
        ),
        (
            "json_schema_with_system",
            client,
            types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0,
                system_instruction=system_instruction,
            ),
        ),
        (
            "json_schema_v1beta",
            beta_client,
            types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0,
            ),
        ),
        (
            "plain_text_v1beta",
            beta_client,
            types.GenerateContentConfig(temperature=0),
        ),
    ]

    for name, probe_client, config in variants:
        try:
            response = probe_client.models.generate_content(
                model=model,
                contents=prompt,
                config=config,
            )
            text = getattr(response, "text", "") or ""
            if not text.strip():
                print(f"FAIL {name}: status=EMPTY message=empty response text")
                continue
            print(f"OK {name}")
        except Exception as exc:
            status = safe_text(getattr(exc, "status", None), api_key)
            code = safe_text(getattr(exc, "code", None), api_key)
            print(
                f"FAIL {name}: status={status} code={code} "
                f"message={error_message(exc, api_key)}"
            )


if __name__ == "__main__":
    main()
