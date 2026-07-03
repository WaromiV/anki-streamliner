"""Anki Streamliner package."""

from __future__ import annotations

__all__ = ["__version__"]


def __getattr__(name: str):
    if name == "__version__":
        return "0.1.0"
    raise AttributeError(name)
