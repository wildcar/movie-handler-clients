"""MCP client for ``rutracker-torrent-mcp``."""

from __future__ import annotations

from typing import Any

from .mcp_client import BaseMCPClient

# rutracker-torrent-mcp numbers a magnet of an unknown topic from here up.
_SYNTHETIC_TOPIC_BASE = 10**14


def topic_url(topic_id: int) -> str | None:
    """Forum link of a topic, or None for a magnet without a topic."""
    if topic_id >= _SYNTHETIC_TOPIC_BASE:
        return None
    return f"https://rutracker.org/forum/viewtopic.php?t={topic_id}"


class RutrackerTorrentMCPClient(BaseMCPClient):
    """Calls the rutracker tools."""

    async def search_torrents(
        self,
        query: str,
        *,
        category: int | None = None,
        min_seeders: int = 0,
        limit: int = 10,
        tg_user_id: int | None = None,
    ) -> dict[str, Any]:
        args: dict[str, Any] = {"query": query, "min_seeders": min_seeders, "limit": limit}
        if category is not None:
            args["category"] = category
        return await self.call_tool("search_torrents", args, tg_user_id=tg_user_id)

    async def get_torrent_file(
        self, topic_id: int, *, tg_user_id: int | None = None
    ) -> dict[str, Any]:
        return await self.call_tool(
            "get_torrent_file", {"topic_id": topic_id}, tg_user_id=tg_user_id
        )

    async def get_magnet_link(
        self, topic_id: int, *, tg_user_id: int | None = None
    ) -> dict[str, Any]:
        return await self.call_tool(
            "get_magnet_link", {"topic_id": topic_id}, tg_user_id=tg_user_id
        )

    async def get_topic_info(
        self, topic_id: int, *, tg_user_id: int | None = None
    ) -> dict[str, Any]:
        """Fetch title + forum + size for a rutracker topic. No .torrent download."""
        return await self.call_tool("get_topic_info", {"topic_id": topic_id}, tg_user_id=tg_user_id)

    async def register_magnet(
        self, magnet: str, topic_id: int | None = None, *, tg_user_id: int | None = None
    ) -> dict[str, Any]:
        """Make a pasted magnet usable by the topic tools. Answers like `get_topic_info`."""
        args: dict[str, Any] = {"magnet": magnet}
        if topic_id is not None:
            args["topic_id"] = topic_id
        return await self.call_tool("register_magnet", args, tg_user_id=tg_user_id)
