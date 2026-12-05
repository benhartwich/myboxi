"""Key test piece: printed key caps over 16 mm panel push buttons (docs/gehaeuse.md).

A piece of top wall with one pill key (two buttons wired in parallel) and three round keys,
the caps in three gap sizes, a holder plate for the buttons and shims for fine adjustment.
It answers before the cube redesign: does a cap held captive by its collar click well, does
it stick, and which gap suits the printer.

Assembly frame: the outer face of the wall is the top (z = WALL_T), the inside is below z = 0.
Button dimensions are measured on the bought R13-507 style buttons except the height of the
ring under the head; shims under the posts take up the difference and print tolerances.
"""

from __future__ import annotations

from dataclasses import dataclass

from manifold3d import CrossSection, Manifold

from myboxi_case.export import stl, zip_bytes
from myboxi_case.geom import (
    bbox,
    circle,
    cylinder_z,
    prism,
    rounded_rect,
    union,
)
from myboxi_case.render import Item, render

WALL_T = 3.0  # like the case wall; the cap top is flush with the outer face
PLATE = (146.0, 56.0)  # wall piece and holder plate, x and y
PLATE_R = 6.0

# 16 mm panel push button (R13-507 type), measured.
BUTTON_HOLE = 16.0  # thread measured Ø 15.5
RING_D = 19.0  # measured; sits on the holder plate
RING_H = 1.5  # not measured yet: assumed low, the shims add the rest
HEAD_D = 13.0
KNOB_POCKET = HEAD_D + 1.0  # recess under the cap that centres it on the head
HEAD = 6.0  # height of the head above the ring
TRAVEL = 1.5  # pressed, the head stands 4.5 above the ring

PILL = (50.0, 16.0)  # opening, length and width
PILL_PITCH = 25.0  # two buttons under each pill: nut and spanner need Ø 24
ROUND = 18.0  # opening of a round key
GAPS = (0.2, 0.3, 0.4)  # per side; marked by 2, 3 or 4 dots under the cap

COLLAR_T = 2.0  # under the wall, larger than the opening: the cap cannot be pulled out
COLLAR_W = 1.6  # overlap with the wall around the opening
POCKET_D = 1.2  # depth of the recess, inside the collar
PRELOAD = 0.3  # the button presses the cap against the wall: no rattling

HOLDER_T = 3.0
POST_R = 4.5
POST_INSET = 7.0
PILOT_R = 1.25  # self-tapping M3
SCREW_R = 1.7
SHIMS = (0.5, 1.0, 2.0)  # four of each, one stack per post
SHIM_R = (4.0, 1.7)

PILL_X = 35.0
ROUND_XS = (80.0, 106.0, 132.0)
MID_Y = PLATE[1] / 2

CAP_COLOR = "#f4efe3"
WALL_COLOR = "#d8c7a6"
HOLDER_COLOR = "#8c8c8c"
BUTTON_COLOR = "#2b2b2b"


@dataclass(frozen=True)
class KeyPart:
    name: str  # file name without suffix
    label: str
    solid: Manifold  # assembly frame
    color: str
    flip: bool  # printed upside down (outer face on the bed)
    count: int = 1


def holder_top() -> float:
    """Top of the holder plate without shims: the head lifts the cap by PRELOAD."""
    return -(COLLAR_T - POCKET_D) - RING_H - HEAD + PRELOAD


def button_points() -> list[tuple[float, float]]:
    pill = [(PILL_X - PILL_PITCH / 2, MID_Y), (PILL_X + PILL_PITCH / 2, MID_Y)]
    return pill + [(x, MID_Y) for x in ROUND_XS]


def post_points() -> list[tuple[float, float]]:
    w, d = PLATE
    i = POST_INSET
    return [(i, i), (w - i, i), (i, d - i), (w - i, d - i)]


def _pill(length: float, width: float) -> CrossSection:
    return rounded_rect(
        PILL_X - length / 2, MID_Y - width / 2, PILL_X + length / 2, MID_Y + width / 2, width / 2
    )


def openings() -> list[CrossSection]:
    return [_pill(*PILL)] + [circle(ROUND / 2, x, MID_Y) for x in ROUND_XS]


def wall() -> Manifold:
    w, d = PLATE
    plate = prism(rounded_rect(0, 0, w, d, PLATE_R), 0.0, WALL_T)
    posts = [cylinder_z(POST_R, x, y, holder_top(), 0.01) for x, y in post_points()]
    solid = union([plate, *posts])
    holes = [prism(o, -1.0, WALL_T + 1.0) for o in openings()]
    pilots = [cylinder_z(PILOT_R, x, y, holder_top() - 1.0, WALL_T - 1.0) for x, y in post_points()]
    return solid - union([*holes, *pilots])


def _dots(n: int, x: float, r: float) -> Manifold:
    """``n`` dots on the underside of a cap, on a short arc in front of the button."""
    z = -COLLAR_T
    pts = [(x + (i - (n - 1) / 2) * 2.2, MID_Y - r) for i in range(n)]
    return union([cylinder_z(0.6, px, py, z - 1.0, z + 0.6) for px, py in pts])


def cap(kind: str, gap: float) -> Manifold:
    """One cap: flush top through the opening, collar under the wall, recess for each head."""
    n = GAPS.index(gap) + 2
    if kind == "pill":
        top = _pill(PILL[0] - 2 * gap, PILL[1] - 2 * gap)
        collar = _pill(PILL[0] + 2 * COLLAR_W, PILL[1] + 2 * COLLAR_W)
        heads = [(PILL_X - PILL_PITCH / 2, MID_Y), (PILL_X + PILL_PITCH / 2, MID_Y)]
        dots = _dots(n, PILL_X, 7.0)
    else:
        x = ROUND_XS[GAPS.index(gap)]
        top = circle(ROUND / 2 - gap, x, MID_Y)
        collar = circle(ROUND / 2 + COLLAR_W, x, MID_Y)
        heads = [(x, MID_Y)]
        dots = _dots(n, x, 9.4)
    body = union([prism(top, 0.0, WALL_T), prism(collar, -COLLAR_T, 0.0)])
    pockets = [cylinder_z(KNOB_POCKET / 2, hx, hy, -COLLAR_T - 1.0, -COLLAR_T + POCKET_D)
               for hx, hy in heads]  # fmt: skip
    return body - union([*pockets, dots])


def holder() -> Manifold:
    w, d = PLATE
    z1 = holder_top()
    plate = prism(rounded_rect(0, 0, w, d, PLATE_R), z1 - HOLDER_T, z1)
    z0 = z1 - HOLDER_T - 1
    holes = [cylinder_z(BUTTON_HOLE / 2, x, y, z0, z1 + 1) for x, y in button_points()]
    screws = [cylinder_z(SCREW_R, x, y, z0, z1 + 1) for x, y in post_points()]
    return plate - union([*holes, *screws])


def shim(thickness: float) -> Manifold:
    hole = cylinder_z(SHIM_R[1], 0, 0, -1, thickness + 1)
    return cylinder_z(SHIM_R[0], 0, 0, 0, thickness) - hole


def buttons() -> Manifold:
    """Stand-in for the bought buttons: collar on the holder, head at its lowest height."""
    z = holder_top()
    out: list[Manifold] = []
    for x, y in button_points():
        out += [
            cylinder_z(RING_D / 2, x, y, z, z + RING_H),
            cylinder_z(HEAD_D / 2, x, y, z + RING_H, z + RING_H + HEAD),
            cylinder_z(BUTTON_HOLE / 2 - 0.3, x, y, z - 22.0, z),
        ]
    return union(out)


def parts() -> list[KeyPart]:
    out = [
        KeyPart("wand", "Wandstück", wall(), WALL_COLOR, flip=True),
        KeyPart("halteplatte", "Halteplatte", holder(), HOLDER_COLOR, flip=False),
    ]
    for g in GAPS:
        tag = f"{round(g * 10)}"
        out.append(KeyPart(f"pille-0{tag}", f"Pille, Spalt {g:.1f} mm", cap("pill", g),
                           CAP_COLOR, flip=True))  # fmt: skip
        out.append(KeyPart(f"rund-0{tag}", f"Runde Kappe, Spalt {g:.1f} mm", cap("round", g),
                           CAP_COLOR, flip=True))  # fmt: skip
    for t in SHIMS:
        name = f"scheibe-{t:.1f}".replace(".", "_")
        out.append(KeyPart(name, f"Distanzscheibe {t:.1f} mm", shim(t), HOLDER_COLOR,
                           flip=False, count=4))  # fmt: skip
    return out


def print_solid(p: KeyPart) -> Manifold:
    """``p`` in print orientation, standing on z = 0."""
    m = p.solid.mirror((0, 0, 1)) if p.flip else p.solid
    x0, y0, z0, *_ = bbox(m)
    return m.translate((-x0, -y0, -z0))


def preview(explode: float = 0.0) -> bytes:
    """PNG: the wall with all caps and the holder; the first pill cap sits in the opening."""
    items = [Item(wall(), WALL_COLOR)]
    items.append(Item(cap("pill", GAPS[1]), CAP_COLOR, (0, 0, explode)))
    for g in GAPS:
        items.append(Item(cap("round", g), CAP_COLOR, (0, 0, explode)))
    items.append(Item(holder(), HOLDER_COLOR, (0, 0, -explode)))
    items.append(Item(buttons(), BUTTON_COLOR, (0, 0, -explode)))
    return render(items, size=(900, 600), pitch=-28.0 if explode else 28.0)


README = """Tasten-Teststück (Myboxi)
========================

Prüft vor dem neuen Würfel-Gehäuse, ob gedruckte Kappen über 16-mm-Drucktastern
(R13-507-Bauart) gut klicken, nicht klemmen und nicht herausgezogen werden können.

Teile
-----
- wand.stl: Wandstück, Außenseite nach unten drucken (liegt schon so).
  Fuzzy Skin nur „Kontur“ (Außenkontur), nie an den Öffnungen.
- pille-02/-03/-04.stl, rund-02/-03/-04.stl: Kappen mit 0,2 / 0,3 / 0,4 mm Spalt
  je Seite. Erkennbar an 2, 3 oder 4 Punkten unten. Oberseite liegt auf dem Bett.
- halteplatte.stl: hält die Taster (Mutter von unten).
- scheibe-*.stl: je 4 Distanzscheiben 0,5 / 1 / 2 mm. Der Generator nimmt einen
  1,5 mm hohen Ring am Taster an; ist er höher, gleichen die Scheiben das aus.

Dazu: 5 Taster 16 mm, 4 Schrauben M3 × 12 (selbstschneidend, oder M3 in den
Pfosten vorbohren), Litzen. Die beiden Taster unter der Pille parallel anschließen.

Zusammenbau
-----------
1. Taster in die Halteplatte stecken, schwarzer Kragen oben, Mutter von unten.
2. Wandstück mit der Außenseite nach unten hinlegen. Kappen von innen in die
   Öffnungen legen (Kragen innen).
3. Halteplatte auflegen, Taster zeigen auf die Kappen, mit M3 an die Pfosten
   schrauben. Zuerst ohne Scheiben.
4. Ist ein Taster schon ohne Druck ausgelöst oder lässt sich eine Kappe kaum
   drücken: Scheiben unter alle vier Pfosten legen, bis die Kappe gerade nicht
   mehr klappert. Notieren, wie viel es war.

Was zurückmelden
----------------
- Welcher Spalt (0,2 / 0,3 / 0,4) läuft leicht, ohne zu klappern?
- Wie viele Millimeter Scheiben waren nötig?
- Löst die Pille überall aus, auch ganz am Ende gedrückt?
- Klick angenehm? Kappe bleibt sicher drin, auch wenn man daran zieht?
"""


def bundle_zip() -> bytes:
    entries: list[tuple[str, str | bytes]] = [("LIESMICH.txt", README)]
    for p in parts():
        entries.append((f"{p.name}.stl", stl(print_solid(p), p.name)))
    entries.append(("vorschau.png", preview()))
    return zip_bytes(entries)
