"""What a person can choose in "Box gestalten". Frozen and canonical, so equal choices give equal
files and digests."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Annotated, Literal, Self, cast

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from myboxi_case import GENERATOR_VERSION, text

MAX_NAME = 14

Form = Literal["radio", "cube", "bear", "cat", "bunny", "unicorn", "frog", "stereo", "kuschel"]
Board = Literal["zero2w", "pi4"]
Power = Literal["usbc", "powerbank"]
Grille = Literal["dots", "stars", "hearts", "lines"]
Colors = Literal["multi", "mono"]
Fastening = Literal["self_tap", "insert"]

# Filament-like colours: key -> (label, sRGB hex). Keys are part of URLs and files.
PALETTE: dict[str, tuple[str, str]] = {
    "creme": ("Creme", "#F3EAD7"),
    "sand": ("Sand", "#E3C79F"),
    "apricot": ("Apricot", "#E0874F"),
    "sonne": ("Sonnengelb", "#F2C66D"),
    "moos": ("Moosgrün", "#2E6B5C"),
    "salbei": ("Salbei", "#9BC7B5"),
    "himmel": ("Himmelblau", "#9CC9E6"),
    "flieder": ("Flieder", "#C4B2E0"),
    "rosa": ("Rosa", "#F2B8C6"),
    "rot": ("Rot", "#D64541"),
    "braun": ("Braun", "#8B5E3C"),
    "anthrazit": ("Anthrazit", "#3A3F3E"),
    "weiss": ("Weiß", "#FAFAF7"),
}
ColorKey = Literal[
    "creme", "sand", "apricot", "sonne", "moos", "salbei", "himmel", "flieder", "rosa", "rot",
    "braun", "anthrazit", "weiss",
]  # fmt: skip


# Colours that suit each form (body, front, accent, snout); used while none are chosen. The
# snout is the sculpted face of the animal boxes.
SUGGESTED: dict[str, tuple[str, str, str, str]] = {
    "radio": ("sand", "moos", "creme", "creme"),
    "stereo": ("sand", "moos", "creme", "creme"),
    "kuschel": ("sand", "creme", "moos", "creme"),  # sand body, cream keys, moss name and rim
    "cube": ("sand", "rot", "weiss", "creme"),  # a wooden frame with red fields
    "bear": ("braun", "sand", "anthrazit", "creme"),
    "unicorn": ("weiss", "flieder", "sonne", "rosa"),
    "cat": ("apricot", "creme", "anthrazit", "weiss"),
    "bunny": ("flieder", "weiss", "anthrazit", "rosa"),
    "frog": ("moos", "salbei", "anthrazit", "sonne"),
}
STEREO_PARTS: dict[str, object] = {"board": "pi4", "power": "usbc", "speaker": 50, "button": 24}
KUSCHEL_PARTS: dict[str, object] = {"board": "pi4", "power": "usbc", "speaker": 50, "button": 16}
FIXED_PARTS: dict[str, dict[str, object]] = {"stereo": STEREO_PARTS, "kuschel": KUSCHEL_PARTS}

ROLES = ("body", "front", "accent", "muzzle")
Role = Literal["body", "front", "accent", "muzzle"]


def _squash(value: object) -> object:
    return " ".join(value.split()) if isinstance(value, str) else value


def _name(value: str) -> str:
    missing = text.supported(value)
    if missing:
        chars = " ".join(sorted(missing))
        raise ValueError(f"Diese Zeichen gibt es in der Schrift nicht: {chars}")
    return value


class CaseConfig(BaseModel):
    """One case configuration. The case is outside the device protocol (docs/gehaeuse.md)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    form: Form = "radio"
    board: Board = "zero2w"
    power: Power = "usbc"
    name: Annotated[
        str, BeforeValidator(_squash), Field(max_length=MAX_NAME), AfterValidator(_name)
    ] = ""
    grille: Grille = "dots"
    speaker: Literal[40, 50, 57] = 40
    button: Literal[16, 24] = 16
    colors: Colors = "multi"
    # None: the colour suggested for the form (SUGGESTED).
    color_body: ColorKey | None = None
    color_front: ColorKey | None = None
    color_accent: ColorKey | None = None
    color_muzzle: ColorKey | None = None
    tolerance: Annotated[float, Field(ge=0.1, le=0.4)] = 0.2
    fastening: Fastening = "self_tap"

    @model_validator(mode="before")
    @classmethod
    def _fixed_parts(cls, data: object) -> object:
        """The stereo radio and the Kuschelwürfel are built around fixed parts (Pi 4, two
        Visaton FRS 5 X, USB-C; 24 or 16 mm buttons). Other choices for them would not change
        them, so they are set."""
        if not isinstance(data, dict):
            return data
        fields = cast("dict[str, object]", data)
        fixed = FIXED_PARTS.get(str(fields.get("form")))
        return {**fields, **fixed} if fixed else fields

    @field_validator("tolerance")
    @classmethod
    def _tolerance_steps(cls, value: float) -> float:
        return round(round(value / 0.05) * 0.05, 2)

    @classmethod
    def from_query(cls, query: Mapping[str, str]) -> Self:
        """Parse URL query values (strings); unknown keys are rejected."""
        data: dict[str, object] = {}
        for key, value in query.items():
            if key in ("speaker", "button"):
                data[key] = int(value) if value.isdigit() else value
            elif key == "tolerance":
                try:
                    data[key] = float(value)
                except ValueError:
                    data[key] = value
            else:
                data[key] = value
        return cls.model_validate(data)

    def query(self) -> dict[str, str]:
        """Only the choices that differ from the defaults, as URL query values."""
        default = CaseConfig()
        out: dict[str, str] = {}
        for key in type(self).model_fields:
            value = getattr(self, key)
            if value is not None and value != getattr(default, key):
                out[key] = str(value)
        return out

    def canonical_json(self) -> str:
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def digest(self) -> str:
        data = f"{GENERATOR_VERSION}\n{self.canonical_json()}".encode()
        return hashlib.sha256(data).hexdigest()

    def color_key(self, role: Role) -> str:
        chosen = {
            "body": self.color_body,
            "front": self.color_front,
            "accent": self.color_accent,
            "muzzle": self.color_muzzle,
        }
        return chosen[role] or SUGGESTED[self.form][ROLES.index(role)]

    def color(self, role: Role) -> str:
        return PALETTE[self.color_key(role)][1]
