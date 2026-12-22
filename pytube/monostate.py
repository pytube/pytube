from collections.abc import Callable
from typing import Any


class Monostate:
    def __init__(
        self,
        on_progress: Callable[[Any, bytes, int], None] | None,
        on_complete: Callable[[Any, str | None], None] | None,
        title: str | None = None,
        duration: int | None = None,
        video_id: str | None = None,
    ):
        self.on_progress = on_progress
        self.on_complete = on_complete
        self.title = title
        self.duration = duration
        self.video_id = video_id
