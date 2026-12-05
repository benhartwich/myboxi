"""Key test piece (docs/gehaeuse.md, "Tasten-Teststück")."""

from __future__ import annotations

import io
import zipfile

import pytest

from myboxi_case import keytest
from myboxi_case.geom import bbox


def test_parts_are_solid() -> None:
    for p in keytest.parts():
        assert not p.solid.is_empty(), p.name
        assert p.solid.genus() >= 0, p.name


@pytest.mark.parametrize("kind", ["pill", "round"])
@pytest.mark.parametrize("gap", keytest.GAPS)
def test_cap_moves_freely_but_is_captive(kind: str, gap: float) -> None:
    cap = keytest.cap(kind, gap)
    wall = keytest.wall()
    assert (cap ^ wall).volume() < 1e-6  # no overlap at rest
    # Pressed by the button's travel it still clears the wall; pulled out, the collar stops it.
    assert (cap.translate((0, 0, -keytest.TRAVEL)) ^ wall).volume() < 1e-6
    assert (cap.translate((0, 0, 0.5)) ^ wall).volume() > 1.0
    assert bbox(cap)[5] == pytest.approx(keytest.WALL_T)  # flush with the outer face


def test_holder_has_a_hole_per_button() -> None:
    holder = keytest.holder()
    z = keytest.holder_top() - keytest.HOLDER_T / 2
    for x, y in keytest.button_points():
        probe = keytest.cylinder_z(keytest.BUTTON_HOLE / 2 - 0.1, x, y, z - 0.1, z + 0.1)
        assert (probe ^ holder).volume() < 1e-6


def test_pressed_collar_clears_the_button_ring() -> None:
    # Ring of the button is about 2 mm high (stand-in); the pressed cap must stay above it.
    ring_top = keytest.holder_top() + 2.0
    collar_bottom = -keytest.COLLAR_T - keytest.TRAVEL
    assert collar_bottom > ring_top + 0.5


def test_posts_reach_the_holder() -> None:
    assert bbox(keytest.wall())[2] == pytest.approx(keytest.holder_top(), abs=0.01)


def test_print_orientation_on_bed() -> None:
    for p in keytest.parts():
        assert bbox(keytest.print_solid(p))[2] == pytest.approx(0.0, abs=1e-6)


def test_zip_is_deterministic() -> None:
    data = keytest.bundle_zip()
    assert data == keytest.bundle_zip()
    names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert "LIESMICH.txt" in names
    assert "wand.stl" in names
    assert sum(n.startswith(("pille", "rund")) for n in names) == 6
