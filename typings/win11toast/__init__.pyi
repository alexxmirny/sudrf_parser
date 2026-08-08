"""Minimal type stub for win11toast (covers only the surface this project uses)."""

from collections.abc import Callable


def toast(
    title: str = "",
    body: str = "",
    icon: str = "",
    on_click: Callable[..., object] | None = None,
    audio: object = None,
    duration: str = "short",
    launch: str = "",
    **kwargs: object,
) -> None: ...
