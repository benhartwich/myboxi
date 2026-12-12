"""Kuschelwürfel: a soft pillow-shaped cube with printed key caps and the speakers in the sides.

One colour body with large radii at every edge. The figure stands on a raised plate in the
middle of the top: a separate cup through a hole in the top, with the NFC board inside right
under its skin, held from inside by a screwed retainer. Two short pill keys (- and +) sit
beside it, play/pause and next on the front; all caps are soft cushions that stand out of the
wall. A band of holes runs round the middle (as much smooth wall above it as below): open in
front of the speakers and as vents at the back, shallow dimples elsewhere. Name pressed into
the front below it.

The key caps follow the key test piece (keytest.py): a collar under the wall keeps each cap
captive, it presses on a 16 mm push button held by a plate behind the wall. The speakers
(Visaton FRS 5 X) are screwed through their lugs to pads on the side walls; a closed cup over
each is the chamber. The microphone board hangs 36 mm under the top, below the NFC reader;
four tubes lead from the sound holes down to it.

Walls are described in local frames (see Frame): u and v along the wall, w out of the case,
the inner face at w = 0 and the outer face at w = thickness.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np
from manifold3d import CrossSection, Manifold

from myboxi_case import components, keytest, parts, patterns, text
from myboxi_case.build import (
    TOOL_ACCENT,
    TOOL_BODY,
    TOOL_FRONT,
    CaseModel,
    Piece,
)
from myboxi_case.components import (
    BOARDS,
    FRS5X_DEPTH,
    FRS5X_FRAME_R,
    FRS5X_LUG,
    FRS5X_T,
    MIC_HOLES,
    Component,
    board_footprint,
    board_holes,
)
from myboxi_case.config import CaseConfig, Grille
from myboxi_case.geom import (
    bounds,
    box,
    circle,
    cylinder_z,
    prism,
    profile,
    rect,
    rounded_prism,
    rounded_rect,
    section_union,
    union,
)
from myboxi_case.layout import (
    BASE,
    COLUMN_R,
    ENGRAVE,
    KUSCHEL_R,
    SOCKET_ROUND,
    STANDOFF_H,
    STANDOFF_R,
    WALL,
    Layout,
    Symbol,
    layout_for,
)

# Shape: a pillow. Rounded vertical edges (layout.KUSCHEL_R), a large radius at the top edge
# and at the bottom edge. Both turn into 45° where they meet the top and the bottom face: the
# body prints upside down on its top, and the bottom edge is the top of the print.
TOP_R = 34.0
BOTTOM_R = 26.0

# Keys (keytest.py has the measured button and the cap dimensions).
KEY_GAP = 0.3  # per side, until the key test says otherwise
PILL = (22.0, 16.0)  # opening of a pill key along x and y: one button under its middle
PILL_X = 34.0  # distance of the pill centres from the left and right faces, beside the plate
FRONT_KEYS = (58.0, 102.0)  # x of play/pause and next on the front
FRONT_KEY_Z = 114.0  # above the band of holes
FRONT_ROUND = 20.0  # opening of a front key
PROUD = {"top": 4.5, "front": 4.0}  # caps stand out of the wall like cushions
CUSHION = 0.55  # the cushion's flat top is this share of the half width in from its edge
HOLD = (keytest.COLLAR_T - keytest.POCKET_D) + keytest.RING_H + keytest.HEAD - keytest.PRELOAD
BUTTON_BODY = (8.0, 22.0)  # radius, length below the holder (with screw terminals; measure)
NUT_R, NUT_T = 11.0, 4.0  # M16 nut under the holder, turned by hand or with pliers
PILL_POSTS = ((PILL_X, 64.0), (PILL_X, 96.0))  # holder posts of the left pill; mirrored right
POST_R = 3.5

# Plate for the figure: a cup through a hole in the top, 3 mm proud; the NFC board lies in it
# right under its skin. A retainer screwed to two bosses holds cup and board from inside.
PLATE_R = 31.0
PLATE_GAP = 0.3
PLATE_SKIN = 1.6
PLATE_RING = 2.4  # accent ring round the edge of the plate
FLANGE = (33.0, 2.0)  # radius, thickness under the top
CUP_IN = 29.9  # inside: the PN532 board's corners reach 29.5
RETAINER_T = 2.5
RETAINER_RING = (27.2, 29.4)  # presses the board's corners, clear of the parts under it
RETAINER_BOSSES = ((80.0, 42.0), (80.0, 118.0))
RETAINER_BOSS_R = 3.5

# Band of holes round the middle: as much smooth wall above it as below.
BAND_Z = (58.0, 102.0)
DIMPLE = 1.0
NAME_DEPTH = 1.0  # the name is pressed into the front, in the body's colour
VENT = (40.0, 120.0, 60.0)  # back: through holes between these x, above this z

# Speakers in the side walls (centre y and z from the layout).
GRILLE_R = 21.0  # inside the 46 mm cutout
SEAT = (23.0, 27.5, 4.0)  # ring the frame lies on (with a 1 mm gasket): inner, outer radius, height
GASKET = 1.0
LUG_PAD = (3.5, 5.0, 5.0)  # half width (along the lug), half height, height: the lugs lie on it
LUG_PITCH = 30.0  # holes 60 mm apart
CHAMBER_R, CHAMBER_WALL = 35.0, 2.4
CHAMBER_CYL = 41.5  # cylinder from the wall, then a 45° cone that closes to CHAMBER_TIP
CHAMBER_TIP = 7.0
BOSS_R, BOSS_H, BOSS_AT = 4.0, 6.0, 43.0  # chamber screw bosses on the diagonals
EAR_T = 2.4

# Inside.
MIC_TUBE = (3.8, 1.2, 1.5)  # inner radius, wall, gap above the board (foam ring)
AMP_HW104 = (21.0, 18.0, 5.0)  # PAM8403 board (HW-104): length, width, height with parts
AMP_AT = (24.0, 40.0)  # corner of its tray on the base


@dataclass(frozen=True)
class Frame:
    """A wall: origin on its inner face, unit vectors along it (u, v) and out of the case (w).

    Every frame is a rotation (determinant +1), so solids keep their orientation.
    """

    origin: tuple[float, float, float]
    u: tuple[float, float, float]
    v: tuple[float, float, float]
    w: tuple[float, float, float]
    thickness: float

    def place(self, m: Manifold) -> Manifold:
        mat = np.column_stack([self.u, self.v, self.w, self.origin]).astype(np.float64)
        return m.transform(mat)


def frames(lay: Layout) -> dict[str, Frame]:
    s, h = lay.width, lay.height
    return {
        "top": Frame((0, 0, h - lay.top_t), (1, 0, 0), (0, 1, 0), (0, 0, 1), lay.top_t),
        "front": Frame((0, WALL, 0), (1, 0, 0), (0, 0, 1), (0, -1, 0), WALL),
        "left": Frame((WALL, 0, 0), (0, -1, 0), (0, 0, 1), (-1, 0, 0), WALL),
        "right": Frame((s - WALL, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0), WALL),
        "back": Frame((0, s - WALL, 0), (-1, 0, 0), (0, 0, 1), (0, 1, 0), WALL),
    }


def slab(section: CrossSection, w0: float, w1: float) -> Manifold:
    """``section`` in u/v as a solid between w0 and w1 (local frame)."""
    return prism(section, w0, w1)


def wedge_post(u: float, v: float, half: float, depth: float) -> Manifold:
    """A square post standing ``depth`` out of a vertical wall, with a 45° slope above it.

    The body prints upside down: the slope keeps the post's upper face from overhanging.
    """
    post = box(u - half, v - half, -depth, u + half, v + half, 0.01)
    foot = box(u - half, v - half, -0.01, u + half, v + half + depth, 0.01)
    return Manifold.batch_hull([post, foot])


# --- keys ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Key:
    key: str  # piece key of the cap
    label: str
    frame: str
    opening: CrossSection  # in u/v
    heads: tuple[tuple[float, float], ...]  # buttons under the cap (u, v)
    symbol: CrossSection  # engraved on the cap, in u/v

    @property
    def side(self) -> str:
        return self.key.removeprefix("cap_")


def keys(lay: Layout) -> list[Key]:
    s, y = lay.width, lay.depth / 2
    out: list[Key] = []
    pl, pw = PILL
    pills: tuple[tuple[str, str, float, Symbol], ...] = (
        ("cap_minus", "Taste Leiser", PILL_X, "minus"),
        ("cap_plus", "Taste Lauter", s - PILL_X, "plus"),
    )
    for key, label, x, sym in pills:
        opening = rounded_rect(x - pl / 2, y - pw / 2, x + pl / 2, y + pw / 2, pw / 2)
        heads = ((x, y),)
        symbol = patterns.symbol(sym, 6.0).translate((x, y))
        out.append(Key(key, label, "top", opening, heads, symbol))
    fronts: tuple[tuple[str, str, float, Symbol], ...] = (
        ("cap_play", "Taste Play/Pause", FRONT_KEYS[0], "play_pause"),
        ("cap_next", "Taste Weiter", FRONT_KEYS[1], "next"),
    )
    for key, label, x, sym in fronts:
        opening = circle(FRONT_ROUND / 2, x, FRONT_KEY_Z)
        symbol = patterns.symbol(sym, 6.5).translate((x, FRONT_KEY_Z))
        out.append(Key(key, label, "front", opening, ((x, FRONT_KEY_Z),), symbol))
    return out


def cushion(face: CrossSection, w0: float, proud: float, steps: int = 8) -> Manifold:
    """A soft top on ``face`` from w0 up by ``proud``: a quarter round that ends in a flat top."""
    half = min(x1 - x0 for x0, x1 in (bounds(face)[0::2], bounds(face)[1::2])) / 2
    layers: list[Manifold] = []
    for i in range(steps + 1):
        a = math.pi / 2 * i / steps
        inset = half * CUSHION * (1 - math.cos(a))
        w = w0 + proud * math.sin(a)
        layers.append(slab(face.offset(-inset), w - 0.01, w))
    return Manifold.batch_hull(layers)


def cap(k: Key, t: float) -> tuple[Manifold, Manifold]:
    """Cap and its engraved symbol (local frame): a cushion that stands out of the wall, a
    collar under the wall, a recess for each button head."""
    face = k.opening.offset(-KEY_GAP)
    proud = PROUD[k.frame]
    top = union([slab(face, 0.0, t), cushion(face, t - 0.01, proud)])
    collar = slab(k.opening.offset(keytest.COLLAR_W), -keytest.COLLAR_T, 0.0)
    pockets = [
        cylinder_z(keytest.KNOB_POCKET / 2, u, v, -keytest.COLLAR_T - 1.0,
                   -keytest.COLLAR_T + keytest.POCKET_D)
        for u, v in k.heads
    ]  # fmt: skip
    inlay = slab(k.symbol, t + proud - ENGRAVE, t + proud + 0.01) ^ top
    return union([top, collar]) - union([*pockets, inlay]), inlay


def holder_outline(k: Key, posts: list[tuple[float, float]]) -> CrossSection:
    rings = [circle(keytest.RING_D / 2 + 1.0, u, v) for u, v in k.heads]
    return CrossSection.batch_hull([*rings, *[circle(POST_R + 1.5, u, v) for u, v in posts]])


def holder_posts(k: Key, lay: Layout) -> list[tuple[float, float]]:
    if k.frame == "top":
        right = k.key == "cap_plus"
        return [(lay.width - u if right else u, v) for u, v in PILL_POSTS]
    # Front: one rib between the two keys carries both screws.
    mid = (FRONT_KEYS[0] + FRONT_KEYS[1]) / 2
    return [(mid, FRONT_KEY_Z - 8.0), (mid, FRONT_KEY_Z + 8.0)]


def holder(k: Key, lay: Layout, posts: list[tuple[float, float]]) -> Manifold:
    """The plate behind the wall that holds the buttons (local frame)."""
    plate = slab(holder_outline(k, posts), -HOLD - keytest.HOLDER_T, -HOLD)
    cuts = [
        cylinder_z(keytest.BUTTON_HOLE / 2, u, v, -HOLD - 5.0, -HOLD + 1.0) for u, v in k.heads
    ] + [cylinder_z(keytest.SCREW_R, u, v, -HOLD - 5.0, -HOLD + 1.0) for u, v in posts]
    return plate - union(cuts)


def button_solids(k: Key) -> Manifold:
    """Stand-ins for the buttons (local frame): ring and head above the holder, nut and body
    below it. The head touches the cap's recess at rest."""
    z = -HOLD
    out: list[Manifold] = []
    for u, v in k.heads:
        ring_top = z + keytest.RING_H
        head_top = -keytest.COLLAR_T + keytest.POCKET_D
        out += [
            cylinder_z(keytest.RING_D / 2, u, v, z, ring_top),
            cylinder_z(keytest.HEAD_D / 2, u, v, ring_top, head_top),
            cylinder_z(NUT_R, u, v, z - keytest.HOLDER_T - NUT_T, z - keytest.HOLDER_T),
            cylinder_z(BUTTON_BODY[0], u, v, z - keytest.HOLDER_T - BUTTON_BODY[1], z),
        ]
    return union(out)


# --- band of holes --------------------------------------------------------------------


SIDES = ("front", "right", "back", "left")  # in order around the case (counter-clockwise)


def _pattern(kind: Grille) -> tuple[float, CrossSection, float]:
    """Pitch, one opening (centred on 0) and its radius."""
    if kind == "dots":
        return 4.0, CrossSection.circle(1.35), 1.35
    if kind == "stars":
        return 8.0, patterns.star(3.4, 2.0), 3.4
    if kind == "hearts":
        return 8.2, patterns.heart(6.8), 3.7
    return 5.5, CrossSection(), 1.5  # lines: rings around the case


def _closing(kind: Grille) -> float:
    """Radius that closes notches in the openings: the material tip between a heart's lobes
    stays blunt enough for a vertical wall."""
    return 1.0 if kind == "hearts" else 0.45


def band_grid(lay: Layout, kind: Grille) -> list[tuple[float, float]]:
    """Centres (p, z) of the band's openings, p measured along the outer surface around the
    case from the start of the front's flat face. The pitch is stretched a little so that the
    rows close on themselves; the front is centred on a column."""
    face, arc = lay.width - 2 * KUSCHEL_R, KUSCHEL_R * math.pi / 2
    perimeter = 4 * (face + arc)
    pitch, _, r = _pattern(kind)
    z0, z1 = BAND_Z
    if kind == "lines":
        n = int((z1 - z0 - 2 * r) / pitch)
        start = (z0 + z1) / 2 - n * pitch / 2
        return [(0.0, start + i * pitch) for i in range(n + 1)]
    cols = round(perimeter / pitch)
    pitch = perimeter / cols
    # Hearts nest badly in offset rows (a tip between two lobes): they get square rows.
    row_h = _pattern(kind)[0] * (1.0 if kind == "hearts" else math.sqrt(3) / 2)
    rows = int((z1 - z0 - 2 * r) / row_h)
    zc = (z0 + z1) / 2
    out: list[tuple[float, float]] = []
    for j in range(rows + 1):
        z = zc + (j - rows / 2) * row_h
        shift = pitch / 2 if j % 2 else 0.0
        out += [((face / 2 + i * pitch + shift) % perimeter, z) for i in range(cols)]
    return out


def _segment(lay: Layout, p: float) -> tuple[str, float]:
    """Where p lies: a side and u in its frame, or a corner ("c" + side before it) and the
    angle in radians turned from that side."""
    face, arc = lay.width - 2 * KUSCHEL_R, KUSCHEL_R * math.pi / 2
    i = int(p // (face + arc)) % 4
    rest = p - i * (face + arc)
    side = SIDES[i]
    if rest < face:
        u0 = KUSCHEL_R if side in ("front", "right") else KUSCHEL_R - lay.width
        return side, u0 + rest
    return "c" + side, (rest - face) / KUSCHEL_R


def corner_frame(lay: Layout, side: str, angle: float) -> Frame:
    """A frame tangent to the rounded vertical edge after ``side``, turned by ``angle``."""
    f = frames(lay)[side]
    n, t = np.array(f.w), np.array(f.u)
    w = n * math.cos(angle) + t * math.sin(angle)
    u = t * math.cos(angle) - n * math.sin(angle)
    s, r = lay.width, KUSCHEL_R
    centre = {
        "front": (s - r, r), "right": (s - r, s - r), "back": (r, s - r), "left": (r, r),
    }[side]  # fmt: skip
    inner = r - WALL
    origin = (float(centre[0] + w[0] * inner), float(centre[1] + w[1] * inner), 0.0)
    return Frame(
        origin,
        (float(u[0]), float(u[1]), 0.0),
        (0.0, 0.0, 1.0),
        (float(w[0]), float(w[1]), 0.0),
        WALL,
    )


def band(lay: Layout, kind: Grille, side: str) -> tuple[CrossSection, CrossSection]:
    """Through openings and dimples of one flat side (u/v of its frame)."""
    s, r = lay.width, KUSCHEL_R
    positive = side in ("front", "right")  # left and back run along -y and -x
    lo, hi = (r, s - r) if positive else (r - s, -r)
    _, item, rad = _pattern(kind)
    if kind == "lines":
        items = [rect(lo, z - rad, hi, z + rad) for _, z in band_grid(lay, kind)]
    else:
        items = [
            item.translate((u, z))
            for p, z in band_grid(lay, kind)
            for where, u in (_segment(lay, p),)
            if where == side
        ]
    if side in ("left", "right"):
        sy, sz = lay.speaker
        disc = circle(GRILLE_R, -sy if side == "left" else sy, sz)
        if kind == "lines":
            inside = [(i ^ disc.offset(-1.5)).offset(1.5) ^ disc for i in items]
            openings = section_union([i for i in inside if i.area() > 3.0])
        else:
            openings = section_union([i for i in items if (i - disc).is_empty()])
    elif side == "back":
        vx0, vx1, vz = VENT
        vent = rect(-vx1, vz, -vx0, BAND_Z[1])
        openings = section_union([i for i in items if (i - vent).is_empty()])
    else:
        openings = CrossSection()
    # Close sharp notches (a heart's top) that would print as slivers in a vertical wall:
    # each opening on its own, so neighbours do not merge.
    c = _closing(kind)
    openings = section_union([p.offset(c).offset(-c) for p in openings.decompose()])
    near = openings.offset(1.0)
    if kind == "lines":
        dimpled = parts.dimples(section_union(items), openings) - near
    else:  # whole dimples only: a cut one leaves sharp tips
        dimpled = section_union([i for i in items if (i ^ near).is_empty()])
    dimpled = section_union([p.offset(c).offset(-c) for p in dimpled.decompose()])
    kept = [p for p in dimpled.decompose() if p.area() > 3.0 and not p.offset(-0.6).is_empty()]
    return openings, section_union(kept)


def corner_dimples(lay: Layout, kind: Grille) -> Manifold:
    """The band where it runs round the four vertical edges: dimples only."""
    r = KUSCHEL_R
    if kind == "lines":
        rings: list[Manifold] = []
        for side in SIDES:
            f = frames(lay)[side]
            cx, cy, _ = corner_frame(lay, side, 0.0).origin
            n = np.array(f.w)
            cx, cy = cx - n[0] * (r - WALL), cy - n[1] * (r - WALL)
            quarter = box(0.0, 0.0, -1.0, r + 2.0, r + 2.0, lay.height + 1.0)
            turn = {"front": -90.0, "right": 0.0, "back": 90.0, "left": 180.0}[side]
            quarter = quarter.rotate((0.0, 0.0, turn)).translate((cx, cy, 0.0))
            for _, z in band_grid(lay, kind):
                ring = cylinder_z(r + 1.0, cx, cy, z - 1.5, z + 1.5) - cylinder_z(
                    r - DIMPLE, cx, cy, z - 2.0, z + 2.0
                )
                rings.append(ring ^ quarter)
        return union(rings)
    _, item, _ = _pattern(kind)
    item = item.offset(_closing(kind)).offset(-_closing(kind))
    out: list[Manifold] = []
    for p, z in band_grid(lay, kind):
        where, angle = _segment(lay, p)
        if where.startswith("c"):
            f = corner_frame(lay, where[1:], angle)
            out.append(f.place(slab(item.translate((0.0, z)), WALL - DIMPLE, WALL + 1.0)))
    return union(out)


# --- the parts ------------------------------------------------------------------------


def _turn(r: float) -> float:
    """Inset of the face where a rounded edge of radius r with its 45° end meets it."""
    return 2 * r * (1 - 1 / math.sqrt(2))


def pillow(outline: CrossSection, h: float, r_top: float, r_bottom: float) -> Manifold:
    """Prism from z=0 to h with rounded top and bottom edges, both ending in 45°."""
    top = rounded_prism(outline, h, r_top)
    bottom = rounded_prism(outline, h, r_bottom).mirror((0, 0, 1)).translate((0, 0, h))
    return top ^ bottom


BASE_INSET = WALL + _turn(BOTTOM_R)  # the bottom opening, where the base sits


def _columns(lay: Layout) -> list[tuple[float, float]]:
    """Screw columns in the four corners, inside the base's outline with room for the screws."""
    k = (KUSCHEL_R - BASE_INSET - 4.2) / math.sqrt(2)
    c = KUSCHEL_R - k
    s = lay.width
    return [(c, c), (s - c, c), (c, s - c), (s - c, s - c)]


def _speaker_centre(lay: Layout, side: str) -> tuple[float, float]:
    sy, sz = lay.speaker
    return (-sy if side == "left" else sy, sz)


def _lug_points(lay: Layout, side: str) -> list[tuple[float, float]]:
    u, v = _speaker_centre(lay, side)
    return [(u - LUG_PITCH, v), (u + LUG_PITCH, v)]


def _boss_points(lay: Layout, side: str) -> list[tuple[float, float]]:
    u, v = _speaker_centre(lay, side)
    d = BOSS_AT / math.sqrt(2)
    return [(u + su * d, v + sv * d) for su in (-1, 1) for sv in (-1, 1)]


def body(cfg: CaseConfig, lay: Layout, g: parts.Geometry) -> parts.Shape:
    fr = frames(lay)
    s, h, tt = lay.width, lay.height, lay.top_t
    top_in = h - tt
    tol = cfg.tolerance
    outline = profile(s, s, KUSCHEL_R, KUSCHEL_R)
    outer = pillow(outline, h, TOP_R, BOTTOM_R)
    # Inside, the walls follow the outside; the 45° part at the bottom lies WALL away from the
    # outer one, and below it the wall drops straight to the opening for the base.
    z0 = WALL * (math.sqrt(2) - 1)
    inner = outline.offset(-WALL)
    upper = rounded_prism(inner, top_in, TOP_R - WALL)
    lower = rounded_prism(inner, h, BOTTOM_R).mirror((0, 0, 1)).translate((0, 0, h + z0))
    mouth = prism(outline.offset(-BASE_INSET), -1.0, z0 + 0.01)
    shell = outer - union([upper ^ lower, mouth])

    m3 = g.pilot(parts.PILOT_M3)
    m25 = g.pilot(parts.PILOT_M25)
    features: list[Manifold] = []
    pilots: list[Manifold] = []
    holes: list[Manifold] = []

    # Corner columns for the base.
    for x, y in _columns(lay):
        features.append(cylinder_z(COLUMN_R, x, y, BASE, top_in + 0.01))
        # A rib out to the corner keeps the free-standing column straight.
        cx = 0.0 if x < s / 2 else s
        cy = 0.0 if y < s / 2 else s
        features.append(
            Manifold.batch_hull(
                [cylinder_z(1.0, x, y, BASE, top_in + 0.01),
                 cylinder_z(1.0, (x + 3 * cx) / 4, (y + 3 * cy) / 4, BASE, top_in + 0.01)]
            )
        )  # fmt: skip
        pilots.append(cylinder_z(m3, x, y, BASE - 1.0, BASE + 14.0))

    # Keys: openings, holder posts.
    for k in keys(lay):
        f = fr[k.frame]
        holes.append(f.place(slab(k.opening, -1.0, f.thickness + 1.0)))
        for u, v in holder_posts(k, lay):
            if k.frame == "top":
                # Joined to the side wall, so no thin gap stays between post and wall.
                wx = WALL - 0.5 if u < s / 2 else s - WALL + 0.5
                post = Manifold.batch_hull(
                    [cylinder_z(POST_R, u, v, -HOLD, 0.01),
                     box(min(u, wx), v - POST_R, -HOLD, max(u, wx), v + POST_R, 0.01)]
                )  # fmt: skip
            else:
                post = wedge_post(u, v, POST_R, HOLD)
            features.append(f.place(post))
            # Under the top's rounded edge the plate is thin: the pilots stop in the posts.
            end = -0.5 if k.frame == "top" else f.thickness - 1.0
            pilots.append(f.place(cylinder_z(m3, u, v, -HOLD - 1.0, end)))

    # Hole for the plate (the NFC reader lies in it), bosses for its retainer; the microphone
    # board under the top, sound tubes down to the microphones.
    fx, fy = lay.figure
    holes.append(cylinder_z(PLATE_R + PLATE_GAP, fx, fy, top_in - 1.0, h + 1.0))
    for bx, by in RETAINER_BOSSES:
        features.append(cylinder_z(RETAINER_BOSS_R, bx, by, top_in - FLANGE[1], top_in + 0.01))
        pilots.append(cylinder_z(m25, bx, by, top_in - FLANGE[1] - 1.0, h - 1.0))
    features += parts.mic_frame(g)
    mx, my = lay.mic or (s / 2, s / 2)
    tube_r, tube_wall, tube_gap = MIC_TUBE
    tube_z = top_in - lay.mic_gap + tube_gap
    for dx, dy in MIC_HOLES:
        features.append(cylinder_z(tube_r + tube_wall, mx + dx, my + dy, tube_z, top_in + 0.01))
        holes.append(cylinder_z(tube_r, mx + dx, my + dy, tube_z - 1.0, top_in + 0.01))
    holes += parts.mic_holes(g)

    # Speakers: seat ring and lug pads; bosses for the chamber.
    for side in ("left", "right"):
        f = fr[side]
        su, sv = _speaker_centre(lay, side)
        r_in, r_out, seat_h = SEAT
        seat = cylinder_z(r_out, su, sv, -seat_h, 0.01) - cylinder_z(r_in, su, sv, -seat_h - 1, 1)
        features.append(f.place(seat))
        pw, ph, pad_h = LUG_PAD
        for u, v in _lug_points(lay, side):
            pad = Manifold.batch_hull(
                [box(u - pw, v - ph, -pad_h, u + pw, v + ph, 0.01),
                 box(u - pw, v - ph, -0.01, u + pw, v + ph + pad_h, 0.01)]
            )  # fmt: skip
            features.append(f.place(pad))
            pilots.append(f.place(cylinder_z(m3, u, v, -pad_h - 1.0, f.thickness - 1.0)))
        for u, v in _boss_points(lay, side):
            boss = Manifold.batch_hull(
                [cylinder_z(BOSS_R, u, v, -BOSS_H, 0.01),
                 box(u - BOSS_R, v - BOSS_R, -0.01, u + BOSS_R, v + BOSS_R + BOSS_H, 0.01)]
            )  # fmt: skip
            # The 45° foot of the lower bosses must not reach into the chamber's rim.
            boss -= cylinder_z(CHAMBER_R + CHAMBER_WALL + 0.3, su, sv, -BOSS_H - 1.0, 0.02)
            features.append(f.place(boss))
            pilots.append(f.place(cylinder_z(m25, u, v, -BOSS_H - 1.0, f.thickness - 1.0)))

    # USB-C socket at the back.
    sx, sz = lay.socket
    back = fr["back"]
    holes.append(back.place(cylinder_z(SOCKET_ROUND / 2 + tol, -sx, sz, -1.0, WALL + 1.0)))

    shell = union([shell, union(features) ^ outer]) - union(pilots)

    # Band of holes on all four sides.
    dimples: list[Manifold] = []
    for side in ("front", "left", "right", "back"):
        f = fr[side]
        openings, dimple = band(lay, cfg.grille, side)
        if not openings.is_empty():
            holes.append(f.place(slab(openings, -SEAT[2] - 1.0, f.thickness + 1.0)))
        dimples.append(f.place(slab(dimple, f.thickness - DIMPLE, f.thickness + 1.0)))
    dimples.append(corner_dimples(lay, cfg.grille))
    shell -= union([*holes, *dimples])

    # The name is pressed into the front, in the body's colour.
    if cfg.name:
        nx0, nz0, nx1, nz1 = lay.name_box
        label = text.fitted(cfg.name, nx1 - nx0, (nz1 - nz0) * 0.8, 5.0)
        _, ly0, _, ly1 = bounds(label)
        label = label.translate(((nx0 + nx1) / 2, (nz0 + nz1) / 2 - (ly0 + ly1) / 2))
        shell -= fr["front"].place(slab(label, WALL - NAME_DEPTH, WALL + 1.0))
    return parts.Shape(shell, Manifold())


def plate(lay: Layout) -> tuple[Manifold, Manifold]:
    """The raised plate the figure stands on and its accent ring: a cup through the top with a
    flange under it, the NFC board inside right under its skin."""
    fx, fy = lay.figure
    top_in = lay.height - lay.top_t
    z1 = lay.height - lay.figure_recess
    flange_r, flange_t = FLANGE
    solid = union([
        cylinder_z(PLATE_R, fx, fy, top_in - 0.01, z1),
        cylinder_z(flange_r, fx, fy, top_in - flange_t, top_in),
    ])  # fmt: skip
    solid -= cylinder_z(CUP_IN, fx, fy, top_in - flange_t - 1.0, z1 - PLATE_SKIN)
    ring = circle(PLATE_R, fx, fy) - circle(PLATE_R - PLATE_RING, fx, fy)
    inlay = prism(ring, z1 - ENGRAVE, z1 + 0.01) ^ solid
    return solid - inlay, inlay


def retainer(lay: Layout, tol: float) -> Manifold:
    """Screwed to two bosses under the top: holds the plate's flange and presses the NFC board
    into the plate with a ring on its corners. The board's parts and wires pass the middle."""
    fx, fy = lay.figure
    top_in = lay.height - lay.top_t
    z1 = top_in - FLANGE[1]
    outline = CrossSection.batch_hull(
        [circle(FLANGE[0], fx, fy), *[circle(RETAINER_BOSS_R + 1.0, x, y)
                                      for x, y in RETAINER_BOSSES]]
    )  # fmt: skip
    w, d = components.PN532
    window = rect(fx - w / 2 + 1.5, fy - d / 2 + 1.5, fx + w / 2 - 1.5, fy + d / 2 - 1.5)
    base_ = prism(outline - window, z1 - RETAINER_T, z1)
    board_bottom = top_in + lay.nfc_lift - components.PCB
    r0, r1 = RETAINER_RING
    ring = cylinder_z(r1 - tol, fx, fy, z1 - 0.01, board_bottom) - cylinder_z(
        r0, fx, fy, z1 - 1.0, board_bottom + 1.0
    )
    screws = [cylinder_z(1.45, x, y, z1 - RETAINER_T - 1.0, z1 + 1.0) for x, y in RETAINER_BOSSES]
    return union([base_, ring]) - union(screws)


def chamber(lay: Layout, side: str) -> Manifold:
    """Closed cup over a speaker: cylinder, then a 45° cone; ears on the wall's bosses."""
    f = frames(lay)[side]
    u, v = _speaker_centre(lay, side)
    r_out = CHAMBER_R + CHAMBER_WALL
    cone = r_out - CHAMBER_TIP - CHAMBER_WALL
    outer = Manifold.batch_hull(
        [cylinder_z(r_out, u, v, -CHAMBER_CYL, 0.0),
         cylinder_z(CHAMBER_TIP + CHAMBER_WALL, u, v, -CHAMBER_CYL - cone - 0.01,
                    -CHAMBER_CYL - cone)]
    )  # fmt: skip
    inner = Manifold.batch_hull(
        [cylinder_z(CHAMBER_R, u, v, -CHAMBER_CYL, 0.01),
         cylinder_z(CHAMBER_TIP, u, v, -CHAMBER_CYL - cone + CHAMBER_WALL - 0.01,
                    -CHAMBER_CYL - cone + CHAMBER_WALL)]
    )  # fmt: skip
    ears: list[Manifold] = []
    holes: list[Manifold] = []
    w0 = -BOSS_H
    for bu, bv in _boss_points(lay, side):
        a = math.degrees(math.atan2(bv - v, bu - u))
        reach = BOSS_AT + BOSS_R + 0.5
        # Ear on the boss, and a radial rib under it at 45° (it prints open side up).
        ear = Manifold.batch_hull(
            [box(CHAMBER_R + 0.5, -BOSS_R - 0.5, w0 - EAR_T, BOSS_AT, BOSS_R + 0.5, w0),
             cylinder_z(BOSS_R + 0.5, BOSS_AT, 0.0, w0 - EAR_T, w0)]
        )  # fmt: skip
        drop = reach - r_out
        ribs = [  # two ribs, the screw head between them
            Manifold.batch_hull(
                [
                    box(CHAMBER_R + 0.5, t0, w0 - EAR_T - 0.01, reach - 1.0, t0 + 1.2, w0 - EAR_T),
                    box(
                        CHAMBER_R + 0.5,
                        t0,
                        w0 - EAR_T - drop - 0.01,
                        r_out - 0.6,
                        t0 + 1.2,
                        w0 - EAR_T - drop,
                    ),
                ]
            )
            for t0 in (-BOSS_R - 0.5, BOSS_R - 0.7)
        ]  # fmt: skip
        ears.append(union([ear, *ribs]).rotate((0, 0, a)).translate((u, v, 0)))
        holes.append(cylinder_z(1.45, bu, bv, w0 - 20.0, w0 + 1.0))
    # Cable hole low in the cylinder.
    cable = Manifold.cylinder(10.0, 2.5).rotate((90, 0, 0)).translate((u, v - r_out + 4.0, -20.0))
    solid = union([outer, *ears]) - union([inner, *holes, cable])
    return f.place(solid)


def holder_piece(lay: Layout, k: Key) -> Manifold:
    return frames(lay)[k.frame].place(holder(k, lay, holder_posts(k, lay)))


def base(cfg: CaseConfig, lay: Layout, g: parts.Geometry) -> Manifold:
    tol = cfg.tolerance
    s = lay.width
    footprint = profile(s, s, KUSCHEL_R, KUSCHEL_R).offset(-BASE_INSET - tol)
    solids = [prism(footprint, 0.0, BASE)]
    cuts: list[Manifold] = []
    for x, y in _columns(lay):
        cuts.append(cylinder_z(1.7, x, y, -1.0, BASE + 1.0))
        cuts.append(Manifold.cylinder(1.6, 3.3, 1.7).translate((x, y, -0.01)))
    spec = BOARDS["pi4"]
    pilot = g.pilot(parts.PILOT_M25)
    for hx, hy in board_holes(lay.board, spec):
        solids.append(cylinder_z(STANDOFF_R, hx, hy, BASE - 0.01, BASE + STANDOFF_H))
        cuts.append(cylinder_z(pilot, hx, hy, BASE - 1.0, BASE + STANDOFF_H + 1.0))
    bx0, by0, bx1, by1 = board_footprint(lay.board, spec)
    for i in range(6):
        y = by0 + 12.0 + i * (by1 - by0 - 24.0) / 5
        cuts.append(box(bx0 + 12.0, y - 1.5, -1.0, bx1 - 12.0, y + 1.5, BASE + 1.0))
    # Tray for the amplifier board (double-sided tape or a drop of hot glue).
    ax, ay = AMP_AT
    al, aw, _ = AMP_HW104
    tray = box(
        ax - 1.6, ay - 1.6, BASE - 0.01, ax + al + 1.6 + tol, ay + aw + 1.6 + tol, BASE + 3.0
    )
    solids.append(tray - box(ax, ay, BASE, ax + al + tol, ay + aw + tol, BASE + 4.0))
    for x, y in lay.anchors:
        solids.append(parts.tie_anchor(x, y))
    return union(solids) - union(cuts)


# --- bought parts ---------------------------------------------------------------------


def speakers(lay: Layout) -> list[Component]:
    fr = frames(lay)
    out: list[Component] = []
    for side in ("left", "right"):
        u, v = _speaker_centre(lay, side)
        w = -SEAT[2] - GASKET  # front face of the frame
        lw, lh = FRS5X_LUG
        frame_ = cylinder_z(FRS5X_FRAME_R, u, v, w - FRS5X_T, w)
        lugs = box(u - lw / 2, v - lh / 2, w - FRS5X_T, u + lw / 2, v + lh / 2, w)
        basket = cylinder_z(25.0, u, v, w - FRS5X_DEPTH, w - FRS5X_T)
        out.append(
            Component(
                f"speaker_{side}", "Lautsprecher Visaton FRS 5 X",
                fr[side].place(union([frame_, lugs, basket])), ("body", f"chamber_{side}"),
                "#2b2b2b",
            )
        )  # fmt: skip
    return out


def buttons(lay: Layout) -> list[Component]:
    fr = frames(lay)
    out: list[Component] = []
    for k in keys(lay):
        out.append(
            Component(
                f"button_{k.side}", "Taster 16 mm", fr[k.frame].place(button_solids(k)),
                (f"holder_{k.side}" if k.frame == "top" else "holder_front", k.key), "#2b2b2b",
            )
        )  # fmt: skip
    return out


def amp() -> Component:
    ax, ay = AMP_AT
    al, aw, ah = AMP_HW104
    return Component(
        "line_amp", "Verstärker PAM8403 (HW-104)", box(ax, ay, BASE, ax + al, ay + aw, BASE + ah),
        ("base",), "#1f6f4f",
    )  # fmt: skip


# --- the model ------------------------------------------------------------------------


def build_model(cfg: CaseConfig) -> CaseModel:
    lay = layout_for(cfg)
    g = parts.Geometry(cfg, lay)
    multi = cfg.colors == "multi"
    body_c, front_c, accent_c = cfg.color("body"), cfg.color("front"), cfg.color("accent")

    def piece(
        key: str, label: str, solid: Manifold, color: str, tool: int,
        rotation: tuple[float, float, float], explode: tuple[float, float, float],
        inlay: Manifold | None = None,
    ) -> Piece:  # fmt: skip
        if multi and inlay is not None and not inlay.is_empty():
            return Piece(key, label, solid, color, tool, rotation, explode, inlay, accent_c)
        # Single colour: the engraving stays empty, readable by its shadow.
        return Piece(key, label, solid, color, tool, rotation, explode)

    shape = body(cfg, lay, g)
    pieces = [
        piece("body", "Korpus", shape.solid, body_c, TOOL_BODY, (180, 0, 0), (0, 0, 1)),
        piece("base", "Boden", base(cfg, lay, g), body_c, TOOL_BODY, (0, 0, 0), (0, 0, -1)),
    ]  # fmt: skip
    cap_c, cap_tool = (front_c, TOOL_FRONT) if multi else (body_c, TOOL_BODY)
    disc, ring = plate(lay)
    pieces += [
        piece("plate", "Teller", disc, cap_c, cap_tool, (180, 0, 0), (0, 0, 1.3), ring),
        piece("nfc_holder", "Halter NFC-Modul", retainer(lay, cfg.tolerance), body_c, TOOL_BODY,
              (0, 0, 0), (0, 0, 0.5)),
    ]  # fmt: skip
    fr = frames(lay)
    for k in keys(lay):
        f = fr[k.frame]
        solid, inlay = cap(k, f.thickness)
        # Printed standing on the collar, the cushion up.
        if k.frame == "top":
            rotation, explode = (0.0, 0.0, 0.0), (0.0, 0.0, 1.6)
        else:
            rotation, explode = (-90.0, 0.0, 0.0), (0.0, -1.6, 0.0)
        pieces.append(
            piece(k.key, k.label, f.place(solid), cap_c, cap_tool, rotation, explode,
                  f.place(inlay))
        )  # fmt: skip
    for k in keys(lay):
        if k.frame == "top":
            label = "Tastenhalter " + ("links" if k.side == "minus" else "rechts")
            pieces.append(
                piece(f"holder_{k.side}", label, holder_piece(lay, k), body_c, TOOL_BODY,
                      (0, 0, 0), (0, 0, 0.8))
            )  # fmt: skip
    # One holder carries both front buttons; its screws sit on the rib between them.
    fronts = [k for k in keys(lay) if k.frame == "front"]
    front_key = replace(fronts[0], heads=tuple(h for k in fronts for h in k.heads))
    pieces.append(
        piece("holder_front", "Tastenhalter vorn", holder_piece(lay, front_key), body_c,
              TOOL_BODY, (90, 0, 0), (0, 0.8, 0))
    )  # fmt: skip
    for side, rotation, explode in (
        ("left", (0.0, 90.0, 0.0), (0.8, 0.0, 0.0)),
        ("right", (0.0, -90.0, 0.0), (-0.8, 0.0, 0.0)),
    ):
        label = "Lautsprecherkammer " + ("links" if side == "left" else "rechts")
        pieces.append(
            piece(f"chamber_{side}", label, chamber(lay, side), body_c, TOOL_BODY, rotation,
                  explode)
        )  # fmt: skip
    figure = parts.figure_base(g).solid.translate((0, 0, -lay.figure_recess))
    pieces.append(
        piece("figure", "Figurensockel", figure, accent_c if multi else body_c,
              TOOL_ACCENT if multi else TOOL_BODY, (0, 0, 0), (0, 0, 2))
    )  # fmt: skip

    comps: list[Component] = [
        *components.board(lay, "pi4"),
        replace(components.pn532(lay), mounts=("plate", "nfc_holder")),
        *components.mic_board(lay),
        *buttons(lay),
        *speakers(lay),
        amp(),
    ]
    socket, plug = components.round_socket(lay)
    comps.append(socket)
    return CaseModel(cfg, lay, tuple(pieces), tuple(comps), (plug,))
