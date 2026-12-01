"""Explanations response (api.md: ``GET /analyses/{id}/explanations``)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ExplanationLayerOut(BaseModel):
    """One layer. ``payload.status`` is ``available`` or ``unavailable`` (with a
    ``reason``); ``caveats`` state the nature and limits of every claim in it."""

    model_config = ConfigDict(extra="forbid")

    layer: Literal["deterministic", "shap", "counterfactual", "narrative"]
    payload: dict[str, Any]
    caveats: list[str]


class ExplanationsOut(BaseModel):
    """All four layers in the frozen order (master spec §22)."""

    model_config = ConfigDict(extra="forbid")

    layers: list[ExplanationLayerOut]
