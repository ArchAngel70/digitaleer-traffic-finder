from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from time import monotonic

import httpx

from app.config import get_settings
from app.models.watchlist_item import WatchlistItem


class ClickUpSyncError(Exception):
    pass


@dataclass(frozen=True)
class ClickUpTaskPayload:
    name: str
    markdown_description: str
    tags: list[str]


@dataclass(frozen=True)
class ClickUpListOption:
    id: str
    label: str


@dataclass(frozen=True)
class ClickUpUserOption:
    id: str
    label: str


def clickup_due_date_to_millis(value: date | None) -> int | None:
    if value is None:
        return None
    due_datetime = datetime.combine(value, time.min, tzinfo=timezone.utc)
    return int(due_datetime.timestamp() * 1000)


def build_clickup_task_payload(
    *,
    item_type: str,
    title: str,
    summary: str,
    detail_url: str,
    change_state: str,
    decision_status: str,
    meta: list[str],
    note_text: str | None,
) -> ClickUpTaskPayload:
    tags = ["traffic-finder", "watchlist", item_type.replace("_", "-"), change_state.replace("_", "-")]
    if decision_status and decision_status != "unreviewed":
        tags.append(decision_status.replace("_", "-"))

    lines = [
        f"## Traffic Finder watchlist item",
        "",
        f"**Type:** {item_type}",
        f"**Change state:** {change_state.replace('_', ' ').title()}",
        f"**Decision status:** {decision_status.replace('_', ' ').title()}",
        "",
        summary,
        "",
        "### Signals",
    ]
    lines.extend([f"- {entry}" for entry in meta])
    lines.extend(["", f"### App link", f"- {detail_url}"])
    if note_text:
        lines.extend(["", "### Team note", note_text])
    return ClickUpTaskPayload(name=title, markdown_description="\n".join(lines), tags=tags)


class ClickUpService:
    base_url = "https://api.clickup.com/api/v2"
    _list_options_cache: list[ClickUpListOption] = []
    _list_options_cached_at: float = 0.0
    _list_options_ttl_seconds = 600
    _user_options_cache: list[ClickUpUserOption] = []
    _user_options_cached_at: float = 0.0
    _user_options_ttl_seconds = 600

    def __init__(self) -> None:
        settings = get_settings()
        self.token = settings.clickup_api_token
        self.default_list_id = settings.clickup_list_id
        self.open_status = settings.clickup_open_status
        self.resolved_status = settings.clickup_resolved_status
        self.enabled = settings.clickup_enabled

    def _headers(self) -> dict[str, str]:
        if not self.token:
            raise ClickUpSyncError("ClickUp API token is not configured.")
        return {"Authorization": self.token}

    def _request(self, method: str, path: str, json_body: dict[str, object]) -> dict[str, object]:
        with httpx.Client(timeout=20.0) as client:
            response = client.request(
                method,
                f"{self.base_url}{path}",
                headers=self._headers(),
                json=json_body,
            )
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                detail = response.text.strip() or str(exc)
                raise ClickUpSyncError(detail) from exc
            return response.json()

    def _get(self, path: str) -> dict[str, object]:
        with httpx.Client(timeout=20.0) as client:
            response = client.get(
                f"{self.base_url}{path}",
                headers=self._headers(),
            )
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                detail = response.text.strip() or str(exc)
                raise ClickUpSyncError(detail) from exc
            return response.json()

    @staticmethod
    def _is_missing_task_error(error: ClickUpSyncError) -> bool:
        message = str(error)
        return "ITEM_013" in message or "Task not found" in message

    def list_options(self, *, force_refresh: bool = False) -> list[ClickUpListOption]:
        if not self.enabled:
            return []
        if (
            not force_refresh
            and self.__class__._list_options_cache
            and monotonic() - self.__class__._list_options_cached_at < self.__class__._list_options_ttl_seconds
        ):
            return list(self.__class__._list_options_cache)

        teams_response = self._get("/team")
        teams = teams_response.get("teams", [])
        options: list[ClickUpListOption] = []
        seen_ids: set[str] = set()

        for team in teams:
            team_id = team.get("id")
            team_name = team.get("name", "Workspace")
            if not team_id:
                continue

            spaces_response = self._get(f"/team/{team_id}/space")
            spaces = spaces_response.get("spaces", [])
            for space in spaces:
                space_id = space.get("id")
                space_name = space.get("name", "Space")
                if not space_id:
                    continue

                folderless_lists = self._get(f"/space/{space_id}/list?archived=false").get("lists", [])
                for item in folderless_lists:
                    list_id = str(item.get("id"))
                    if not list_id or list_id in seen_ids:
                        continue
                    seen_ids.add(list_id)
                    options.append(
                        ClickUpListOption(
                            id=list_id,
                            label=f"{team_name} / {space_name} / {item.get('name', list_id)}",
                        )
                    )

                folders_response = self._get(f"/space/{space_id}/folder?archived=false")
                folders = folders_response.get("folders", [])
                for folder in folders:
                    folder_id = folder.get("id")
                    folder_name = folder.get("name", "Folder")
                    if not folder_id:
                        continue
                    folder_lists = self._get(f"/folder/{folder_id}/list?archived=false").get("lists", [])
                    for item in folder_lists:
                        list_id = str(item.get("id"))
                        if not list_id or list_id in seen_ids:
                            continue
                        seen_ids.add(list_id)
                        options.append(
                            ClickUpListOption(
                                id=list_id,
                                label=f"{team_name} / {space_name} / {folder_name} / {item.get('name', list_id)}",
                            )
                        )

        options.sort(key=lambda option: option.label.lower())
        self.__class__._list_options_cache = list(options)
        self.__class__._list_options_cached_at = monotonic()
        return options

    def list_users(self, *, force_refresh: bool = False) -> list[ClickUpUserOption]:
        if not self.enabled:
            return []
        if (
            not force_refresh
            and self.__class__._user_options_cache
            and monotonic() - self.__class__._user_options_cached_at < self.__class__._user_options_ttl_seconds
        ):
            return list(self.__class__._user_options_cache)

        teams_response = self._get("/team")
        teams = teams_response.get("teams", [])
        options: list[ClickUpUserOption] = []
        seen_ids: set[str] = set()

        for team in teams:
            team_name = team.get("name", "Workspace")
            members = team.get("members", [])
            for member in members:
                user = member.get("user", {})
                user_id = str(user.get("id") or "")
                username = user.get("username") or user.get("email") or user.get("initials") or user_id
                email = user.get("email")
                if not user_id or user_id in seen_ids:
                    continue
                seen_ids.add(user_id)
                suffix = f" ({email})" if email else ""
                options.append(ClickUpUserOption(id=user_id, label=f"{team_name} / {username}{suffix}"))

        options.sort(key=lambda option: option.label.lower())
        self.__class__._user_options_cache = list(options)
        self.__class__._user_options_cached_at = monotonic()
        return options

    def sync_watchlist_item(
        self,
        watch_item: WatchlistItem,
        *,
        item_type: str,
        summary: str,
        change_state: str,
        decision_status: str,
        meta: list[str],
        note_text: str | None,
    ) -> None:
        if not self.enabled:
            watch_item.clickup_sync_status = "disabled"
            watch_item.clickup_last_error = None
            return
        target_list_id = watch_item.clickup_list_id or self.default_list_id
        if not target_list_id:
            raise ClickUpSyncError("No ClickUp list is selected for this watched item.")

        payload = build_clickup_task_payload(
            item_type=item_type,
            title=watch_item.title,
            summary=summary,
            detail_url=watch_item.detail_url,
            change_state=change_state,
            decision_status=decision_status,
            meta=meta,
            note_text=note_text,
        )
        request_body = {
            "name": payload.name,
            "markdown_description": payload.markdown_description,
            "tags": payload.tags,
            "priority": 3,
        }
        if watch_item.clickup_assignee_id:
            request_body["assignees"] = [int(watch_item.clickup_assignee_id)] if watch_item.clickup_assignee_id.isdigit() else [watch_item.clickup_assignee_id]
        due_date_millis = clickup_due_date_to_millis(watch_item.clickup_due_date)
        if due_date_millis is not None:
            request_body["due_date"] = due_date_millis
            request_body["due_date_time"] = False
        if change_state == "resolved" and self.resolved_status:
            request_body["status"] = self.resolved_status
        elif change_state != "resolved" and self.open_status:
            request_body["status"] = self.open_status

        if watch_item.clickup_task_id:
            try:
                response = self._request("PUT", f"/task/{watch_item.clickup_task_id}", request_body)
                watch_item.clickup_task_id = str(response.get("id") or watch_item.clickup_task_id)
            except ClickUpSyncError as exc:
                if not self._is_missing_task_error(exc):
                    raise
                watch_item.clickup_task_id = None
                response = self._request("POST", f"/list/{target_list_id}/task", request_body)
                watch_item.clickup_task_id = str(response.get("id"))
        else:
            response = self._request("POST", f"/list/{target_list_id}/task", request_body)
            watch_item.clickup_task_id = str(response.get("id"))

        watch_item.clickup_sync_status = "synced"
        watch_item.clickup_last_synced_at = datetime.now(timezone.utc)
        watch_item.clickup_last_error = None

    def mark_sync_error(self, watch_item: WatchlistItem, error: Exception) -> None:
        watch_item.clickup_sync_status = "error"
        watch_item.clickup_last_error = str(error)
