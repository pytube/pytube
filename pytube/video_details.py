"""Readers for the response of the InnerTube ``next`` endpoint.

The ``next`` response is what the watch page is built from. It is used for the
fields the player response sometimes lacks (title, views, description) and for
the ones only it has (likes). Every reader returns ``None`` (or ``''`` for
likes) rather than raising when YouTube's layout is not the expected one.
"""
import re
from typing import Any

LIKE_BUTTON_ID = "id.video.like.button"


def _dict(node: Any) -> dict:
    return node if isinstance(node, dict) else {}


def _text(node: Any) -> str:
    """Return the text of a ``simpleText`` / ``runs`` / ``content`` node."""
    if not isinstance(node, dict):
        return ""
    if isinstance(node.get("simpleText"), str):
        return node["simpleText"]
    if isinstance(node.get("content"), str):
        return node["content"]
    runs = node.get("runs")
    if isinstance(runs, list):
        return "".join(
            r["text"] for r in runs
            if isinstance(r, dict) and isinstance(r.get("text"), str)
        )
    return ""


def digits(text: str) -> str:
    """Return only the digits of ``text``: ``'1,234 views'`` -> ``'1234'``."""
    return re.sub(r"\D", "", text)


def contents(next_data: dict) -> list:
    """Return the ``contents`` list of the watch page's primary column."""
    node: Any = next_data
    for key in ("contents", "twoColumnWatchNextResults", "results", "results",
                "contents"):
        node = node.get(key) if isinstance(node, dict) else None
    return node if isinstance(node, list) else []


def _renderer(next_data: dict, name: str) -> dict:
    for item in contents(next_data):
        renderer = item.get(name) if isinstance(item, dict) else None
        if isinstance(renderer, dict):
            return renderer
    return {}


def title(next_data: dict) -> str | None:
    """Return the video title, or None."""
    text = _text(_renderer(next_data, "videoPrimaryInfoRenderer").get("title"))
    return text or None


def view_count(next_data: dict) -> int | None:
    """Return the number of views, or None when the page does not state one."""
    renderer = _renderer(next_data, "videoPrimaryInfoRenderer")
    node = renderer.get("viewCount")
    node = node.get("videoViewCountRenderer") if isinstance(node, dict) else None
    text = _text(node.get("viewCount")) if isinstance(node, dict) else ""
    # A live video states how many are watching now, which isn't its views.
    if not text or "watching" in text:
        return None
    # "No views" has no digits and means zero.
    return int(digits(text) or 0)


def description(next_data: dict) -> str | None:
    """Return the video description, or None."""
    secondary = _renderer(next_data, "videoSecondaryInfoRenderer")
    text = _text(secondary.get("attributedDescription")) or _text(
        secondary.get("description")
    )
    if text:
        return text
    panels = next_data.get("engagementPanels") if isinstance(next_data, dict) else None
    for panel in panels if isinstance(panels, list) else []:
        section = _dict(_dict(panel).get("engagementPanelSectionListRenderer"))
        structured = _dict(
            _dict(section.get("content")).get("structuredDescriptionContentRenderer")
        )
        items = structured.get("items")
        for item in items if isinstance(items, list) else []:
            body = _dict(item).get("expandableVideoDescriptionBodyRenderer")
            if isinstance(body, dict):
                text = _text(body.get("attributedDescriptionBodyText"))
                if text:
                    return text
    return None


def _find_like_button(node: Any) -> dict | None:
    if isinstance(node, dict):
        if node.get("accessibilityId") == LIKE_BUTTON_ID:
            return node
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found = _find_like_button(child)
            if found:
                return found
    return None


def likes(next_data: dict) -> str:
    """Return the exact like count as digits, or ``''`` when it is not shown.

    The button's accessibility label (``"like this video along with 576,069
    other people"``) carries the exact count. Its visible title (``"576K"``)
    is rounded, so it is only used when it is a plain number.
    """
    button = _find_like_button(next_data)
    if button is None:
        return ""
    label = button.get("accessibilityText")
    if isinstance(label, str) and digits(label):
        return digits(label)
    shown = button.get("title")
    if isinstance(shown, str) and re.fullmatch(r"[\d,.\s]+", shown):
        return digits(shown)
    return ""
