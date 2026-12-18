"""The configured basket of Tadawul stocks."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field

DEFAULT_BASKET = Path(__file__).resolve().parent / "basket.yaml"


class BasketStock(BaseModel):
    ticker: str
    sector: str
    name: str
    name_ar: str | None = None
    aliases: list[str] = Field(default_factory=list)


class Basket(BaseModel):
    benchmark: str
    stocks: list[BasketStock]

    def aliases(self) -> dict[str, list[str]]:
        return {s.ticker: [s.name.lower(), *s.aliases] for s in self.stocks}


def load_basket(path: str | Path = DEFAULT_BASKET) -> Basket:
    """Load the basket YAML."""
    return Basket.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))
