"""Containers for YouTube video chapters and key moments."""
from dataclasses import dataclass, field
from datetime import timedelta
from typing import List


@dataclass
class ChapterThumbnail:
    """Container for a chapter or key moment thumbnail."""

    width: int
    height: int
    url: str


@dataclass
class Chapter:
    """Container for a YouTube video chapter."""

    title: str
    start_seconds: int
    duration: int
    thumbnails: List[ChapterThumbnail] = field(default_factory=list)

    @property
    def start_label(self) -> str:
        return str(timedelta(seconds=self.start_seconds))

    def __repr__(self) -> str:
        return f"<Chapter: {self.title} | {self.start_label}>"


@dataclass
class KeyMoment:
    """Container for a YouTube video key moment."""

    title: str
    start_seconds: int
    duration: int
    thumbnails: List[ChapterThumbnail] = field(default_factory=list)

    @property
    def start_label(self) -> str:
        return str(timedelta(seconds=self.start_seconds))

    def __repr__(self) -> str:
        return f"<KeyMoment: {self.title} | {self.start_label}>"
