import argparse
from uuid import uuid4

from app.admin.repository import service
from app.admin.repository.audit import write_publication_audit


def _show_plan(plan: dict) -> None:
    print(f"{'Source':52} {'Action':12} Detail")
    print("-" * 96)
    for item in plan["items"]:
        detail = (
            "ready to publish"
            if item["ready"]
            else "; ".join(block["message"] for block in item["blockers"])
        )
        title = str(item.get("display_title") or item.get("title") or "")
        print(f"{title[:52]:52} {item['kind']:12} {detail}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish approved sources left unpublished by earlier work.")
    parser.add_argument("--apply", action="store_true", help="Publish the waiting sources. Default is a dry run.")
    args = parser.parse_args()

    plan = service.build_repository_plan()
    if not plan["items"]:
        print("No approved sources are waiting for publication.")
        return 0

    _show_plan(plan)
    if not args.apply:
        print(f"Dry run: {plan['ready_count']} source(s) ready. No changes were made.")
        return 0
    if plan["ready_count"] == 0:
        print("No waiting source is ready to publish. No changes were made.")
        return 1

    admin = {"user_id": None, "full_name": "Publish waiting sources"}
    try:
        result = service.publish_repository(plan["plan_token"], str(uuid4()), admin)
    except service.PublishRefused as exc:
        print(f"Publication failed: {exc.message}")
        return 1

    version = result["version"]
    write_publication_audit(admin, result["publication"], version)
    print(f"Published repository {version['label']}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
