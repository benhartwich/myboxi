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


def test_each_key_sits_on_one_button(model: CaseModel) -> None:
    buttons = [c for c in model.components if c.key.startswith("button_")]
    assert sorted(c.key for c in buttons) == [
        "button_minus", "button_next", "button_play", "button_plus",
    ]  # fmt: skip
    for c in buttons:
        assert len(c.solid.decompose()) == 1


def test_each_button_is_held_by_its_holder(model: CaseModel) -> None:
    # The holder plate grips the button between ring and nut, around its thread: the
    # button's hull reaches into the plate, the button itself does not.
    for c in model.components:
        if not c.key.startswith("button_"):
            continue
        holders = [m for m in c.mounts if m.startswith("holder_")]
        assert len(holders) == 1, c.key
        plate = model.piece(holders[0]).solid
        assert (c.solid.hull() ^ plate).volume() > 50.0, c.key
        assert (c.solid ^ plate).volume() < 0.01, c.key


def test_printed_parts_do_not_overlap(model: CaseModel) -> None:
    solids = {p.key: p.solid + p.inlay for p in model.pieces}
    keys = sorted(solids)
    for i, a in enumerate(keys):
        for b in keys[i + 1 :]:
            assert (solids[a] ^ solids[b]).volume() < 0.01, (a, b)


def test_nfc_board_lies_in_the_raised_plate(model: CaseModel) -> None:
    lay = model.layout
    plate = model.piece("plate").solid
    nfc = next(c for c in model.components if c.key == "nfc")
    _, _, _, _, _, top = bbox(plate)
    _, _, _, _, _, board_top = bbox(nfc.solid)
    assert top == pytest.approx(lay.height + 3.0)
    assert top - board_top == pytest.approx(1.6)  # the plate's skin
    assert (nfc.solid ^ plate).volume() < 0.01
    assert (nfc.solid ^ model.piece("nfc_holder").solid).volume() < 0.01


def test_readme_names_the_parts(model: CaseModel) -> None:
    data = export.bundle_zip(model)
    readme = zipfile.ZipFile(io.BytesIO(data)).read("LIESMICH.txt").decode()
    assert "Kuschelwürfel" in readme
    assert "PAM8403" in readme
    assert "Fuzzy Skin" in readme
    assert "4 Drucktaster 16 mm" in readme
