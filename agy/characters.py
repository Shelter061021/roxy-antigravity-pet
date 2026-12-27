"""The pet forms and how they map to model families (Gemini Carbon/Hydrogen/Neon/Argon, Claude)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CharacterForm:
    id: str
    name: str
    model_family: str
    accent: str
    tagline: str


FORMS: tuple[CharacterForm, ...] = (
    CharacterForm("roxy_hatless", "洛琪希·脱帽", "hatless", "#7d9df2", "水圣级魔术师（日常脱帽）"),
    CharacterForm("roxy_hat", "洛琪希·法师帽", "hat", "#ecc574", "水圣级魔术师（招牌大法师帽）"),
    CharacterForm("roxy_neko", "洛琪希·猫耳", "neko", "#a78bfa", "害羞的猫耳洛琪希"),
)
FORM_IDS: tuple[str, ...] = tuple(form.id for form in FORMS)
DEFAULT_FORM = "roxy_hatless"
FOLLOW_MODEL = "follow_model"

# Optional follow-model mapping: Neon wears wizard hat, Carbon/Hydrogen hatless, Claude/Argon neko.
_FAMILY_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("neon", "roxy_hat"),
    ("carbon", "roxy_hatless"),
    ("hydrogen", "roxy_hatless"),
    ("hydergon", "roxy_hatless"),
    ("argon", "roxy_neko"),
    ("claude", "roxy_neko"),
)


def form_by_id(form_id: str | None) -> CharacterForm:
    for form in FORMS:
        if form.id == form_id:
            return form
    return form_by_id(DEFAULT_FORM)


def normalize_form(value: object) -> str:
    return value if isinstance(value, str) and value in FORM_IDS else DEFAULT_FORM


def form_for_model_label(label: str | None) -> str | None:
    """Return the matching form id, or None for models with no dedicated form."""
    text = (label or "").lower()
    for keyword, form_id in _FAMILY_KEYWORDS:
        if keyword in text:
            return form_id
    return None


def next_form(current: str) -> str:
    index = FORM_IDS.index(normalize_form(current))
    return FORM_IDS[(index + 1) % len(FORM_IDS)]


def character_dir(root: Path, form_id: str) -> Path:
    return Path(root) / normalize_form(form_id)


def form_tagline(form_id: str, *, lang: str | None = None) -> str:
    from app.i18n import tr

    fid = normalize_form(form_id)
    return tr(f"char.tagline.{fid}", lang=lang)
