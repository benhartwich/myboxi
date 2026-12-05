"""Kuschelwürfel (docs/gehaeuse.md): checks, captive key caps, fixed parts, readme."""

from __future__ import annotations

import io
import zipfile

import pytest
from manifold3d import Manifold

from myboxi_case import export, keytest
from myboxi_case.build import CaseModel, build
from myboxi_case.checks import check
from myboxi_case.config import CaseConfig
from myboxi_case.geom import bbox
from myboxi_case.layout import KUSCHEL


@pytest.fixture(scope="module")
def model() -> CaseModel:
    return build(CaseConfig.model_validate({"form": "kuschel", "name": "Großmama Ölçü"}))


@pytest.mark.parametrize("grille", ["dots", "stars", "hearts", "lines"])
def test_passes_all_checks(grille: str) -> None:
    cfg = CaseConfig.model_validate({"form": "kuschel", "grille": grille, "name": "Mia"})
    assert check(build(cfg)) == []


def test_single_colour_passes_checks() -> None:
    cfg = CaseConfig.model_validate({"form": "kuschel", "colors": "mono", "fastening": "insert"})
    assert check(build(cfg)) == []


def test_parts_are_fixed() -> None:
    cfg = CaseConfig.model_validate({"form": "kuschel", "board": "zero2w", "button": 24})
    assert (cfg.board, cfg.power, cfg.speaker, cfg.button) == ("pi4", "usbc", 50, 16)


def test_fits_small_printers(model: CaseModel) -> None:
    x0, y0, z0, x1, y1, z1 = bbox(model.piece("body").solid)
    assert max(x1 - x0, y1 - y0, z1 - z0) == pytest.approx(KUSCHEL, abs=0.05)


@pytest.mark.parametrize("key", ["cap_minus", "cap_plus", "cap_play", "cap_next"])
def test_caps_move_freely_but_are_captive(model: CaseModel, key: str) -> None:
    body = model.piece("body")
    whole = body.solid + body.inlay
    cap = model.piece(key).solid
    ix, iy, iz = (0.0, 0.0, -1.0) if key in ("cap_minus", "cap_plus") else (0.0, 1.0, 0.0)
    assert (cap ^ whole).volume() < 1e-6

    def moved(d: float) -> Manifold:
        return cap.translate((ix * d, iy * d, iz * d))

    assert (moved(keytest.TRAVEL) ^ whole).volume() < 1e-6  # pressed
    assert (moved(-0.5) ^ whole).volume() > 1.0  # pulled out: the collar stops it


def test_each_pill_sits_on_two_buttons(model: CaseModel) -> None:
    buttons = [c for c in model.components if c.key.startswith("button_")]
    assert sorted(c.key for c in buttons) == [
        "button_minus", "button_next", "button_play", "button_plus",
    ]  # fmt: skip
    for c in buttons:
        n = len(c.solid.decompose())
        assert n == (2 if c.key in ("button_minus", "button_plus") else 1)


def test_readme_names_the_parts(model: CaseModel) -> None:
    data = export.bundle_zip(model)
    readme = zipfile.ZipFile(io.BytesIO(data)).read("LIESMICH.txt").decode()
    assert "Kuschelwürfel" in readme
    assert "PAM8403" in readme
    assert "Fuzzy Skin" in readme
    assert "6 Drucktaster 16 mm" in readme
