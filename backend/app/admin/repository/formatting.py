import re

CATEGORY_LABELS = {
    "applicant_guide": "Applicant guide",
    "service_guide": "Service guide",
    "fee_schedule": "Fee schedule",
    "ordinance": "Ordinance",
    "form": "Form",
    "service_page": "Service page",
}
GUIDE_CATEGORIES = {"applicant_guide", "service_guide"}
V_TAG_PATTERN = re.compile(r"\s+v(\d+)$")


def _num(value: object) -> str:
    try:
        return f"{int(value or 0):,}"
    except (TypeError, ValueError):
        return "0"


def _count_noun(value: object, singular: str, plural: str | None = None) -> str:
    count = int(value or 0)
    word = singular if count == 1 else plural or singular + "s"
    return f"{_num(count)} {word}"


def _items(plan: dict) -> list[dict]:
    return [dict(item) for item in (plan.get("items") or [])]


def _replacements(items: list[dict]) -> list[dict]:
    return [item for item in items if item.get("kind") == "replacement"]


def _new_sources(items: list[dict]) -> list[dict]:
    return [item for item in items if item.get("kind") == "new"]


def banner_label(plan: dict) -> str:
    items = _items(plan)
    replacements = len(_replacements(items))
    new_sources = len(_new_sources(items))
    ready_count = int(plan.get("ready_count") or len(items))
    if replacements == 1 and new_sources == 0:
        return "1 approved replacement ready"
    if replacements > 1 and new_sources == 0:
        return f"{_num(replacements)} approved replacements ready"
    if replacements == 0:
        return f"{_num(ready_count)} approved source ready" if ready_count == 1 else f"{_num(ready_count)} approved sources ready"
    return f"{_num(ready_count)} approved updates ready"


def _staged_phrase(value: object) -> str:
    count = int(value or 0)
    return f"{_count_noun(count, 'new passage', 'new passages')} {'is' if count == 1 else 'are'} staged"


def banner_body(plan: dict) -> str:
    items = _items(plan)
    replacements = _replacements(items)
    ready_count = int(plan.get("ready_count") or len(items))
    new_passages = plan.get("new_passages", sum(int(item.get("new_passages") or 0) for item in items))
    retired_passages = plan.get(
        "retired_passages",
        sum(int(item.get("retired_passages") or 0) for item in items),
    )
    staged = _staged_phrase(new_passages)
    older = _count_noun(retired_passages, "older passage", "older passages")
    if ready_count == 1 and replacements:
        return f"{staged}; {older} will be retired. The public repository still uses the previous guide."
    if replacements:
        return f"{staged}; {older} will be retired. The public repository still uses the current versions."
    source_phrase = "this source" if ready_count == 1 else "these sources"
    return f"{staged}. The public repository does not include {source_phrase} yet."


def _dialog_counts(plan: dict) -> tuple[str, str]:
    items = _items(plan)
    replacements = len(_replacements(items))
    new_sources = len(_new_sources(items))
    pieces: list[str] = []
    if replacements:
        pieces.append(
            "1 approved replacement" if replacements == 1 else f"{_num(replacements)} approved replacements"
        )
    if new_sources:
        pieces.append("1 new source" if new_sources == 1 else f"{_num(new_sources)} new sources")
    new_count = int(plan.get("new_passages") or 0)
    retired_count = int(plan.get("retired_passages") or 0)
    new_phrase = f"{_num(new_count)} new" + ("" if retired_count else (" passage" if new_count == 1 else " passages"))
    if retired_count:
        new_phrase += f" / {_count_noun(retired_count, 'retired passage', 'retired passages')}"
    next_plan = plan.get("next") or {}
    sources = _count_noun(next_plan.get("sources", 0), "approved source", "approved sources")
    passages = _count_noun(next_plan.get("passages", 0), "total passage", "total passages")
    return ", ".join(pieces) + " · " + new_phrase, f"{sources} · {passages}"


def dialog_lines(plan: dict) -> tuple[str, str]:
    return _dialog_counts(plan)


def version_summary(items: list[dict]) -> str:
    rows = [dict(item) for item in (items or [])]
    if len(rows) != 1:
        return f"{_num(len(rows))} sources published"
    item = rows[0]
    title = str(item.get("title") or item.get("display_title") or "")
    category = str(item.get("doc_category") or "")
    category_label = CATEGORY_LABELS.get(category)
    match = V_TAG_PATTERN.search(title)
    if category_label and match:
        return f"{category_label} v{match.group(1)} published"
    return f"{title} published"


def publication_summary(new_passages: object, retired_passages: object, sources: object) -> str:
    return (
        f"{_num(new_passages)} new / "
        f"{_count_noun(retired_passages, 'retired passage', 'retired passages')}; "
        f"{_count_noun(sources, 'source')}"
    )


def _version_totals(version: dict, items: list[dict]) -> tuple[int, int]:
    if version.get("new_passages") is not None or version.get("retired_passages") is not None:
        return (
            int(version.get("new_passages") or 0),
            int(version.get("retired_passages") or 0),
        )
    new_passages = 0
    retired_passages = 0
    for item in items:
        passages = int(item.get("passages") or 0)
        if item.get("action") == "retired":
            retired_passages += passages
        else:
            new_passages += passages
    return new_passages, retired_passages


def success_body(version: dict, items: list[dict]) -> str:
    rows = [dict(item) for item in (items or version.get("items") or [])]
    if any("action" in item for item in rows):
        published_rows = [item for item in rows if item.get("action") != "retired"]
        if published_rows:
            rows = published_rows
    new_passages, retired_passages = _version_totals(version, items or version.get("items") or [])
    new_phrase = _count_noun(new_passages, "new passage", "new passages")
    retired_phrase = _count_noun(retired_passages, "retired passage", "retired passages")
    if len(rows) > 1:
        older_phrase = _count_noun(retired_passages, "older passage", "older passages")
        return (
            "The approved sources are now live. "
            f"{new_phrase} {'was' if new_passages == 1 else 'were'} added and {older_phrase} "
            f"{'was' if retired_passages == 1 else 'were'} retired."
        )
    if len(rows) == 1 and retired_passages > 0:
        category = str(rows[0].get("doc_category") or "")
        noun = "guide" if category in GUIDE_CATEGORIES else "source"
        verb = "replaces" if new_passages == 1 else "replace"
        return (
            f"The approved {noun} is now live. {new_phrase} {verb} {retired_phrase}; "
            f"only the current {noun} grounds future answers."
        )
    return (
        "The approved source is now live. "
        f"{new_phrase} {'was' if new_passages == 1 else 'were'} added."
    )
