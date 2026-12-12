"""Fixed layouts per form, board and power option; shared wall and fit dimensions (mm).

Positions are chosen by hand and verified by checks.py (clearances, NFC range, printability).
Combinations without a checked layout are refused with a German message.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from myboxi_case.characters import CHARACTERS, Character
from myboxi_case.config import CaseConfig, Form

WALL = 2.4  # side and back walls: 6 perimeters with a 0.4 mm nozzle
TOP = 2.0  # top plate above the NFC antenna: thin enough for the reader's range
BASE = 3.0  # base plate
CHAMFER = 2.0  # 45° instead of a fillet on edges that lie on the print bed
TOP_ROUND = 10.0  # the case's top edge: rounded, 45° towards the top face (print bed)
BOTTOM_ROUND = 1.0
FRAME = 9.0  # frame around the coloured fields on the top and the sides, from the edge
FIELD_R = 5.0  # their corner radius
PANEL_T = 3.0  # front panel thickness
RAIL_T = 2.0
RAIL_OVERLAP = 3.0
PANEL_OVERLAP = 3.0  # how far the front panel reaches behind the window frame
WINDOW_R = 9.0
ENGRAVE = 0.6  # three 0.2 mm layers: readable, and one colour change for two-colour prints
RING_R = 22.4  # figure spot on top: a ring around the figure's base (Ø 40)
RING_W = 3.2
COLUMN_R = 4.0
STANDOFF_H = 5.0
STANDOFF_R = 3.0
SPEAKER_RIM = 3.0  # thickness of the speaker frame that the clamp ring presses
SPEAKER_DEPTH = 22.0
SOCKET_HOLE_DX = 12.0  # screw holes of the USB-C panel socket, from its centre (measure!)
MIC_POSTS = (30.0, 150.0, 270.0)  # degrees; clear of the microphones (45° + n·90°) and ports
SOCKET_ROUND = 20.0  # hole for the round USB-C panel socket, M20 thread (measured); drill out if
# the socket needs more (a smaller hole cannot be fixed)

Action = Literal["play_pause", "volume_up", "volume_down", "next"]
Symbol = Literal["play_pause", "plus", "minus", "next"]
SYMBOLS: dict[Action, Symbol] = {
    "play_pause": "play_pause",
    "volume_up": "plus",
    "volume_down": "minus",
    "next": "next",
}


class LayoutError(ValueError):
    """A combination that does not fit; the message is shown to people (German)."""


@dataclass(frozen=True)
class Button:
    action: Action
    x: float
    y: float
    symbol_dy: float  # symbol position relative to the button (front: negative)


@dataclass(frozen=True)
class BoardPlace:
    x: float  # board corner with the lowest x and y after rotation
    y: float
    rotation: Literal[0, 90, 180, 270]  # 0: long side along x, ports facing -y


@dataclass(frozen=True)
class Layout:
    form: Form
    width: float
    depth: float
    height: float
    r_front: float
    r_back: float
    frame_top: float  # window frame above the front panel
    figure: tuple[float, float]  # ring centre on top (x, y)
    buttons: tuple[Button, ...]
    speaker: tuple[float, float]  # centre on the front panel (x, z)
    name_box: tuple[float, float, float, float]  # x0, z0, x1, z1 on the front panel
    board: BoardPlace
    amp: tuple[float, float]  # centre of the amplifier groove (x, y); board stands along x
    socket: tuple[float, float]  # USB-C socket in the back wall (x, z)
    powerbank: tuple[float, float] | None  # corner (x, y) of the compartment
    character: Character | None = None  # ears or horn on top, a face on the front
    anchors: tuple[tuple[float, float], ...] = ()  # cable tie mounts on the base (x, y)
    # Stereo radio: the second speaker (x, z on the front panel), the microphone board under
    # the top (centre x, y), the round USB-C socket and the analog amplifier on the base.
    speaker2: tuple[float, float] | None = None
    mic: tuple[float, float] | None = None
    socket_round: bool = False
    line_amp: tuple[float, float] | None = None  # corner (x, y) of the amplifier's space
    # Kuschelwürfel: its own top thickness, the figure on a raised plate (negative recess) with
    # the NFC board lifted into it, and the microphone board lower under the top (sound tubes
    # lead down to it).
    top_t: float = TOP
    figure_recess: float = 0.0
    nfc_lift: float = 0.0  # the NFC board's top above the top plate's inner face
    mic_gap: float = 1.0  # between the microphone board and the top plate
    mic_posts: tuple[float, ...] = MIC_POSTS

    @property
    def stereo(self) -> bool:
        return self.speaker2 is not None

    @property
    def speakers(self) -> tuple[tuple[float, float], ...]:
        return (self.speaker,) if self.speaker2 is None else (self.speaker, self.speaker2)

    @property
    def ears(self) -> bool:
        return self.character is not None

    @property
    def face(self) -> bool:
        return self.character is not None

    @property
    def ri_front(self) -> float:
        return self.r_front - WALL

    @property
    def panel_x(self) -> tuple[float, float]:
        """Front panel extent: behind the window frame, clear of the rounded front corners."""
        return (WALL + self.ri_front, self.width - WALL - self.ri_front)

    @property
    def window_x(self) -> tuple[float, float]:
        x0, x1 = self.panel_x
        return (x0 + PANEL_OVERLAP, x1 - PANEL_OVERLAP)

    @property
    def window_top(self) -> float:
        return self.height - self.frame_top


def _cube_buttons(width: float) -> tuple[Button, ...]:
    return (
        Button("volume_down", 19.0, 35.0, -14.0),
        Button("volume_up", width - 19.0, 35.0, -14.0),
        Button("play_pause", 19.0, 80.0, 14.0),
        Button("next", width - 19.0, 80.0, 14.0),
    )


def _cube(cfg: CaseConfig) -> Layout:
    w = d = 110.0
    h = 100.0
    if cfg.power == "powerbank":
        raise LayoutError("Eine Powerbank passt nur ins Radio (mit Pi Zero 2 W).")
    if cfg.button != 16:
        raise LayoutError("In Würfel und Tierfiguren passen nur 16-mm-Taster.")
    if cfg.speaker != 40:
        raise LayoutError("In Würfel und Tierfiguren passt ein Lautsprecher mit 40 mm Durchmesser.")
    character = cfg.form if cfg.form in CHARACTERS else None
    animal = character is not None
    board = BoardPlace(22.5, 50.0, 180) if cfg.board == "zero2w" else BoardPlace(12.5, 40.0, 0)
    return Layout(
        form=cfg.form,
        width=w,
        depth=d,
        height=h,
        r_front=12.0,
        r_back=12.0,
        frame_top=15.0,
        figure=(w / 2, 58.0),
        buttons=_cube_buttons(w),
        speaker=(w / 2, 50.0 if animal else 56.0),
        name_box=(22.0, 9.0 if animal else 11.0, w - 22.0, 21.0 if animal else 27.0),
        board=board,
        amp=(24.0, 31.0) if cfg.board == "zero2w" else (60.0, 32.0),
        socket=(75.0, 14.0) if cfg.board == "zero2w" else (30.0, 46.0),
        powerbank=None,
        character=character,
        anchors=((55.0, 42.0), (96.0, 45.0))
        if cfg.board == "zero2w"
        else ((40.0, 32.0), (85.0, 32.0)),
    )


def _radio(cfg: CaseConfig) -> Layout:
    w, d, h = 160.0, 90.0, 100.0
    if cfg.power == "powerbank" and cfg.board == "pi4":
        raise LayoutError("Pi 4 und Powerbank passen nicht gemeinsam ins Radio.")
    buttons = (
        Button("volume_down", 110.0, 28.0, -14.0),
        Button("volume_up", 140.0, 28.0, -14.0),
        Button("play_pause", 110.0, 62.0, 14.0),
        Button("next", 140.0, 62.0, 14.0),
    )
    if cfg.button == 24:
        buttons = (
            Button("volume_down", 100.0, 26.0, -18.0),
            Button("volume_up", 136.0, 26.0, -18.0),
            Button("play_pause", 100.0, 64.0, 18.0),
            Button("next", 136.0, 64.0, 18.0),
        )
    powerbank = cfg.power == "powerbank"
    if cfg.board == "pi4":
        board, amp = BoardPlace(68.5, 20.5, 0), (22.0, 34.0)
        anchors = ((45.0, 45.0), (58.0, 72.0))
    elif powerbank:
        board, amp = BoardPlace(110.0, 12.0, 90), (88.0, 11.0)
        anchors = ((125.0, 82.0), (150.0, 40.0))
    else:
        board, amp = BoardPlace(80.0, 45.0, 180), (86.0, 33.0)
        anchors = ((60.0, 40.0), (120.0, 38.0))
    return Layout(
        form="radio",
        width=w,
        depth=d,
        height=h,
        r_front=6.0,
        r_back=14.0,
        frame_top=12.0,
        figure=(46.0, 45.0),
        buttons=buttons,
        speaker=(42.0, 52.0),
        name_box=(88.0, 34.0, 146.0, 62.0),
        board=board,
        amp=amp,
        socket=(40.0, 40.0 if powerbank else 14.0),
        powerbank=(13.5, 20.0) if powerbank else None,
        anchors=anchors,
    )


def _stereo(cfg: CaseConfig) -> Layout:
    """Stereo radio with a microphone board (docs/gehaeuse.md): two 5 cm speakers in closed
    chambers on the front, figure and microphones on top, the buttons in a row at the back.

    Its parts are fixed (config.STEREO_PARTS): Pi 4, Visaton FRS 5 X, 24 mm buttons, the
    reSpeaker XVF3800 (Ø 100 mm) as USB sound card, and an analog amplifier module.
    """
    w, d, h = 175.0, 175.0, 105.0
    buttons = tuple(
        Button(action, 30.0 + i * 115.0 / 3, 145.0, -20.0)
        for i, action in enumerate(("volume_down", "volume_up", "play_pause", "next"))
    )
    return Layout(
        form="stereo",
        width=w,
        depth=d,
        height=h,
        r_front=6.0,
        r_back=14.0,
        frame_top=12.0,
        figure=(36.0, 45.0),
        buttons=buttons,
        speaker=(49.0, 42.0),
        speaker2=(126.0, 42.0),
        name_box=(24.0, 76.0, w - 24.0, 91.0),
        board=BoardPlace(30.0, 100.0, 0),
        amp=(0.0, 0.0),  # no I2S amplifier
        socket=(140.0, 25.0),
        powerbank=None,
        anchors=((60.0, 92.0), (125.0, 108.0)),
        mic=(114.0, 62.0),
        socket_round=True,
        line_amp=(120.0, 72.0),
    )


KUSCHEL = 160.0  # Kuschelwürfel: edge length
KUSCHEL_R = 32.0  # radius of its vertical edges (kuschel.py has the top and bottom edges)


def _kuschel(cfg: CaseConfig) -> Layout:
    """Kuschelwürfel (docs/gehaeuse.md): one colour, a soft pillow shape, the figure on a raised
    plate in the middle of the top, two short pill keys beside it, play/pause and next on the
    front, the speakers in the side walls behind a band of holes round the middle.

    Its parts are fixed (config.KUSCHEL_PARTS). The keys, speakers, chambers and the band are
    built in kuschel.py; this layout carries the shared positions.
    """
    s = KUSCHEL
    return Layout(
        form="kuschel",
        width=s,
        depth=s,
        height=s,
        r_front=KUSCHEL_R,
        r_back=KUSCHEL_R,
        frame_top=0.0,
        figure=(s / 2, s / 2),
        buttons=(),
        speaker=(s / 2, 75.0),  # y and z of both speakers, on the side walls
        name_box=(42.0, 30.0, s - 42.0, 50.0),
        board=BoardPlace(52.0, 30.0, 90),
        amp=(0.0, 0.0),  # no I2S amplifier
        socket=(110.0, 50.0),
        powerbank=None,
        anchors=((44.0, 100.0), (120.0, 60.0)),
        mic=(s / 2, s / 2 + 10.0),  # behind the plate: clear of the front buttons
        socket_round=True,
        top_t=2.4,
        figure_recess=-3.0,  # the plate stands 3 mm out of the top
        nfc_lift=3.8,  # the board lies right under the plate's 1.6 mm skin
        mic_gap=36.0,
        mic_posts=(30.0, 150.0, 250.0),
    )


def layout_for(cfg: CaseConfig) -> Layout:
    if cfg.form == "kuschel":
        return _kuschel(cfg)
    if cfg.form == "stereo":
        return _stereo(cfg)
    if cfg.form == "radio":
        return _radio(cfg)
    return _cube(cfg)
