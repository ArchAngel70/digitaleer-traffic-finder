from datetime import date
from types import SimpleNamespace

from app.services.clickup import ClickUpListOption, ClickUpService, ClickUpSyncError, ClickUpUserOption, build_clickup_task_payload, clickup_due_date_to_millis


def test_build_clickup_task_payload_includes_core_fields() -> None:
    payload = build_clickup_task_payload(
        item_type="Page decline",
        title="/guides/rv-warranty",
        summary="This page has lost annual sessions and clicks.",
        detail_url="http://127.0.0.1:8000/pages/guides/rv-warranty",
        change_state="worsening",
        decision_status="investigate",
        meta=["Annual session loss: 120", "Diagnosis: visibility drop likely"],
        note_text="Rewrite intro and compare against the stronger guide.",
    )

    assert payload.name == "/guides/rv-warranty"
    assert "Traffic Finder watchlist item" in payload.markdown_description
    assert "Change state:** Worsening" in payload.markdown_description
    assert "Rewrite intro and compare against the stronger guide." in payload.markdown_description
    assert "watchlist" in payload.tags
    assert "worsening" in payload.tags
    assert "investigate" in payload.tags


def test_build_clickup_task_payload_supports_resolved_state_copy() -> None:
    payload = build_clickup_task_payload(
        item_type="Cannibalization query",
        title="rv tax deduction",
        summary="This query is no longer splitting clicks across multiple pages.",
        detail_url="http://127.0.0.1:8000/cannibalization/query?query=rv+tax+deduction&lens=recent",
        change_state="resolved",
        decision_status="monitor",
        meta=["Competing pages: 0", "Leading page share: n/a"],
        note_text=None,
    )

    assert "Change state:** Resolved" in payload.markdown_description
    assert "resolved" in payload.tags


def test_clickup_list_option_keeps_id_and_label() -> None:
    option = ClickUpListOption(id="123", label="Workspace / Space / SEO backlog")

    assert option.id == "123"
    assert option.label.endswith("SEO backlog")


def test_clickup_user_option_keeps_id_and_label() -> None:
    option = ClickUpUserOption(id="42", label="Workspace / Jane Doe (jane@example.com)")

    assert option.id == "42"
    assert "Jane Doe" in option.label


def test_clickup_due_date_to_millis_uses_utc_midnight() -> None:
    millis = clickup_due_date_to_millis(date(2026, 4, 30))

    assert millis == 1777507200000


def test_sync_watchlist_item_recreates_deleted_task(monkeypatch) -> None:
    service = ClickUpService()
    service.enabled = True
    service.default_list_id = "123"
    service.open_status = None
    service.resolved_status = None

    calls: list[tuple[str, str]] = []

    def fake_request(method: str, path: str, json_body: dict[str, object]) -> dict[str, object]:
        calls.append((method, path))
        if method == "PUT":
            raise ClickUpSyncError('{"err":"Task not found, deleted","ECODE":"ITEM_013"}')
        return {"id": "new-task-1"}

    monkeypatch.setattr(service, "_request", fake_request)

    watch_item = SimpleNamespace(
        title="/rv-loans/rv-manufacturers",
        detail_url="http://127.0.0.1:8000/pages/rv-loans/rv-manufacturers",
        clickup_list_id="104350365",
        clickup_assignee_id=None,
        clickup_due_date=None,
        clickup_task_id="old-task-1",
        clickup_sync_status=None,
        clickup_last_synced_at=None,
        clickup_last_error=None,
    )

    service.sync_watchlist_item(
        watch_item,
        item_type="Page decline",
        summary="This page needs attention.",
        change_state="active",
        decision_status="unreviewed",
        meta=["Annual session loss: 10"],
        note_text=None,
    )

    assert calls == [("PUT", "/task/old-task-1"), ("POST", "/list/104350365/task")]
    assert watch_item.clickup_task_id == "new-task-1"
    assert watch_item.clickup_sync_status == "synced"
