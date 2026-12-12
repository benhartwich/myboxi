"""Files for download and preview: STL, 3MF (with tool heads for Orca), preview mesh, ZIP bundle.

Everything is deterministic: the same configuration gives byte-identical files.
"""

from __future__ import annotations

import io
import json
import struct
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

import numpy as np
import numpy.typing as npt
from manifold3d import Manifold

from myboxi_case import GENERATOR_VERSION
from myboxi_case.build import CaseModel, Piece
from myboxi_case.config import PALETTE, CaseConfig, Role
from myboxi_case.geom import bbox, mesh_arrays
from myboxi_case.slicer import U1_FOLDER, u1_project_settings

PLATE = (5.0, 265.0)  # usable area on a Snapmaker U1 plate (270 x 270), x and y
# Kept free for the U1's prime tower (Orca default position 15/220, 30 mm wide, plus brim).
PRIME_TOWER = (0.0, 190.0, 72.0, 270.0)
GAP = 6.0
ZIP_DATE = (2026, 1, 1, 0, 0, 0)
PREVIEW_MAGIC = b"MBXP"
PREVIEW_STEP = 0.01  # mm per int16 unit


def stl(m: Manifold, name: str = "myboxi") -> bytes:
    verts, tris = mesh_arrays(m)
    corners = verts[tris]  # (n, 3, 3)
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = (normals / np.maximum(lengths, 1e-12)).astype(np.float32)
    record = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    record["n"] = normals
    record["v"] = corners
    header = name.encode("ascii", "replace")[:80].ljust(80, b" ")
    return header + struct.pack("<I", len(tris)) + record.tobytes()


@dataclass(frozen=True)
class Placed:
    piece: Piece
    solid: Manifold  # print orientation, placed on its plate
    inlay: Manifold
    plate: int
    panel: Manifold = field(default_factory=Manifold)


Rect = tuple[float, float, float, float]


def _free(r: Rect, taken: list[Rect]) -> bool:
    x0, y0, x1, y1 = r
    lo, hi = PLATE
    if x0 < lo or y0 < lo or x1 > hi or y1 > hi:
        return False
    for tx0, ty0, tx1, ty1 in [*taken, PRIME_TOWER]:
        if x0 < tx1 + GAP and tx0 < x1 + GAP and y0 < ty1 + GAP and ty0 < y1 + GAP:
            return False
    return True


def _spot(w: float, d: float, taken: list[Rect]) -> tuple[float, float] | None:
    lo = PLATE[0]
    xs = {lo, *(r[2] + GAP for r in taken)}
    ys = {lo, *(r[3] + GAP for r in taken)}
    for y in sorted(ys):
        for x in sorted(xs):
            if _free((x, y, x + w, y + d), taken):
                return (x, y)
    return None


def arrange(pieces: Iterable[Piece]) -> list[Placed]:
    """Print-oriented pieces on U1 plates: bottom-left packing, largest first, turned by 90° when
    that fits better. Pieces that do not fit go to the next plate."""
    items: list[tuple[Piece, Manifold, Manifold, Manifold]] = []
    for p in pieces:
        inlay = p.printed(p.inlay) if not p.inlay.is_empty() else Manifold()
        panel = p.printed(p.panel) if not p.panel.is_empty() else Manifold()
        items.append((p, p.printed(p.solid), inlay, panel))

    def area(m: Manifold) -> float:
        x0, y0, _, x1, y1, _ = bbox(m)
        return (x1 - x0) * (y1 - y0)

    items.sort(key=lambda it: -area(it[1]))
    plates: list[list[Rect]] = [[]]
    placed: list[Placed] = []
    for p, solid, inlay, panel in items:
        best: tuple[int, float, float, int] | None = None  # plate, y, x, turn
        for plate, taken in enumerate(plates):
            for turn in (0, 90):
                x0, y0, _, x1, y1, _ = bbox(solid.rotate((0, 0, turn)))
                spot = _spot(x1 - x0, y1 - y0, taken)
                if spot is not None and (best is None or (plate, spot[1], spot[0]) < best[:3]):
                    best = (plate, spot[1], spot[0], turn)
            if best is not None:
                break
        if best is None:
            plates.append([])
            x0, y0, _, x1, y1, _ = bbox(solid)
            best = (len(plates) - 1, PLATE[0], PLATE[0], 0)
        plate, y, x, turn = best
        turned = solid.rotate((0, 0, turn))
        bx0, by0, _, bx1, by1, _ = bbox(turned)
        move = (x - bx0, y - by0, 0.0)
        plates[plate].append((x, y, x + bx1 - bx0, y + by1 - by0))

        def moved(m: Manifold) -> Manifold:
            return m.rotate((0, 0, turn)).translate(move) if not m.is_empty() else m  # noqa: B023

        placed.append(Placed(p, turned.translate(move), moved(inlay), plate, moved(panel)))
    return placed


def _mesh_xml(m: Manifold) -> str:
    verts, tris = mesh_arrays(m)
    v = "".join(f'<vertex x="{a:.4f}" y="{b:.4f}" z="{c:.4f}"/>' for a, b, c in verts.tolist())
    t = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris.tolist())
    return f"<mesh><vertices>{v}</vertices><triangles>{t}</triangles></mesh>"


def threemf(model: CaseModel, *, u1: bool = False) -> list[bytes]:
    """One 3MF per print plate; each object is a printed part, inlays are extra parts of it.

    Colours as 3MF base materials; tool heads in Metadata/model_settings.config, which Orca,
    Snapmaker Orca and Bambu Studio read to assign each part to a filament. ``u1``: a project
    for the Snapmaker U1 that also carries the colours per head (slicer.py).
    """
    placed = arrange(model.pieces)
    plates = max(p.plate for p in placed) + 1
    return [
        _threemf_plate(model, [p for p in placed if p.plate == plate], plate, plates, u1)
        for plate in range(plates)
    ]


PLURAL = {"Ohr": "Ohren", "Auge": "Augen"}


def head_colours(cfg: CaseConfig) -> list[str]:
    """Heads 1 to 4: body and base, front, inlays, the snout of an animal box."""
    return [cfg.color("body"), cfg.color("front"), cfg.color("accent"), cfg.color("muzzle")]


def _threemf_plate(
    model: CaseModel, placed: list[Placed], plate: int, plates: int, u1: bool = False
) -> bytes:
    colors: list[str] = []

    def material(color: str) -> int:
        if color not in colors:
            colors.append(color)
        return colors.index(color)

    objects: list[str] = []
    builds: list[str] = []
    config: list[str] = []
    next_id = 2  # id 1: base materials
    for item in placed:
        p = item.piece
        members = [(p.label, item.solid, p.color, p.tool)]
        if not item.inlay.is_empty():
            members.append((f"{p.label} Einlage", item.inlay, p.inlay_color, p.inlay_tool))
        if not item.panel.is_empty():
            members.append((f"{p.label} Felder", item.panel, p.panel_color, p.panel_tool))
        mesh_ids: list[int] = []
        for label, solid, color, _tool in members:
            objects.append(
                f'<object id="{next_id}" type="model" name={quoteattr(label)} pid="1" '
                f'pindex="{material(color)}">{_mesh_xml(solid)}</object>'
            )
            mesh_ids.append(next_id)
            next_id += 1
        comps = "".join(f'<component objectid="{i}"/>' for i in mesh_ids)
        objects.append(
            f'<object id="{next_id}" type="model" name={quoteattr(p.label)}>'
            f"<components>{comps}</components></object>"
        )
        builds.append(f'<item objectid="{next_id}"/>')
        parts = "".join(
            f'<part id="{mid}" subtype="normal_part">'
            f'<metadata key="name" value={quoteattr(label)}/>'
            f'<metadata key="extruder" value="{tool}"/></part>'
            for mid, (label, _s, _c, tool) in zip(mesh_ids, members, strict=True)
        )
        config.append(
            f'<object id="{next_id}"><metadata key="name" value={quoteattr(p.label)}/>'
            f'<metadata key="extruder" value="{p.tool}"/>{parts}</object>'
        )
        next_id += 1

    bases = "".join(f'<base name="{escape(c)}" displaycolor="{c}FF"/>' for c in colors)
    name = title(model.config) + (f" – Platte {plate + 1} von {plates}" if plates > 1 else "")
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="de-DE" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<metadata name="Title">{escape(name)}</metadata>'
        '<metadata name="Designer">Myboxi (myboxi.eu)</metadata>'
        '<metadata name="LicenseTerms">CC BY-SA 4.0</metadata>'
        f'<resources><basematerials id="1">{bases}</basematerials>{"".join(objects)}</resources>'
        f"<build>{''.join(builds)}</build></model>"
    )
    settings = f'<?xml version="1.0" encoding="UTF-8"?>\n<config>{"".join(config)}</config>'
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="model" '
        'ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
        '<Default Extension="config" ContentType="text/xml"/></Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'
    )
    return zip_bytes(
        [
            ("[Content_Types].xml", content_types),
            ("_rels/.rels", rels),
            ("3D/3dmodel.model", model_xml),
            ("Metadata/model_settings.config", settings),
            *([("Metadata/project_settings.config",
                u1_project_settings(head_colours(model.config)))] if u1 else []),
        ]
    )  # fmt: skip


def zip_bytes(entries: Iterable[tuple[str, str | bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for name, data in entries:
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data.encode() if isinstance(data, str) else data)
    return buf.getvalue()


FORM_LABELS: dict[str, str] = {
    "radio": "Radio",
    "cube": "Würfel",
    "bear": "Bär",
    "unicorn": "Einhorn",
    "cat": "Katze",
    "bunny": "Hase",
    "frog": "Frosch",
    "stereo": "Stereo-Radio",
    "kuschel": "Kuschelwürfel",
}


def title(cfg: CaseConfig) -> str:
    name = f" „{cfg.name}“" if cfg.name else ""
    return f"Myboxi {FORM_LABELS[cfg.form]}{name}"


def file_stem(cfg: CaseConfig) -> str:
    """ASCII-safe file name stem, e.g. ``myboxi-radio-lotta``."""
    table = str.maketrans(
        {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue"}
    )
    name = cfg.name.translate(table).lower()
    slug = "".join(ch if ch.isascii() and ch.isalnum() else "-" for ch in name).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return "-".join(part for part in ("myboxi", cfg.form, slug) if part)


def preview(model: CaseModel, *, components: bool = True) -> bytes:
    """Compact mesh for the web preview (assembly frame).

    Layout: b"MBXP", u32 header length, JSON header, then per mesh int16 positions (x, y, z in
    0.01 mm) and u32 triangle indices, each block padded to 4 bytes.
    """
    meshes: list[tuple[dict[str, object], Manifold]] = []
    for p in model.pieces:
        meshes.append(
            (
                {
                    "key": p.key,
                    "label": p.label,
                    "kind": "part",
                    "color": p.color,
                    "explode": p.explode,
                },
                p.solid,
            )
        )
        if not p.inlay.is_empty():
            meshes.append(
                (
                    {
                        "key": f"{p.key}_inlay",
                        "label": p.label,
                        "kind": "inlay",
                        "color": p.inlay_color,
                        "explode": p.explode,
                    },
                    p.inlay,
                )
            )
        if not p.panel.is_empty():
            meshes.append(
                (
                    {
                        "key": f"{p.key}_panel",
                        "label": p.label,
                        "kind": "inlay",
                        "color": p.panel_color,
                        "explode": p.explode,
                    },
                    p.panel,
                )
            )
    if components:
        for c in model.components:
            meshes.append(
                (
                    {
                        "key": c.key,
                        "label": c.label,
                        "kind": "component",
                        "color": c.color,
                        "explode": (0, 0, 0),
                    },
                    c.solid,
                )
            )
    size = (model.layout.width, model.layout.depth, model.layout.height)
    return encode_preview(meshes, size, GENERATOR_VERSION)


def encode_preview(
    meshes: list[tuple[dict[str, object], Manifold]],
    size: tuple[float, float, float],
    version: str,
) -> bytes:
    """The preview format (see ``preview``) for any list of meshes; also used for figures."""
    blobs: list[bytes] = []
    header: list[dict[str, object]] = []
    for meta, solid in meshes:
        verts, tris = mesh_arrays(solid)
        q = np.round(verts / PREVIEW_STEP).astype("<i2")
        pos = q.tobytes()
        pos += b"\0" * (-len(pos) % 4)
        idx = tris.astype("<u4").tobytes()
        header.append(meta | {"vertices": len(verts), "triangles": len(tris)})
        blobs += [pos, idx]
    info = {
        "version": version,
        "step": PREVIEW_STEP,
        "size": list(size),
        "meshes": header,
    }
    head = json.dumps(info, separators=(",", ":"), ensure_ascii=False).encode()
    head += b" " * (-len(head) % 4)
    return PREVIEW_MAGIC + struct.pack("<I", len(head)) + head + b"".join(blobs)


def read_preview(
    data: bytes,
) -> tuple[dict[str, object], list[tuple[npt.NDArray[np.float32], npt.NDArray[np.uint32]]]]:
    """Decoder for tests (the browser has its own in case.js)."""
    if data[:4] != PREVIEW_MAGIC:
        raise ValueError("not a preview")
    (n,) = struct.unpack("<I", data[4:8])
    info = json.loads(data[8 : 8 + n])
    offset = 8 + n
    out: list[tuple[npt.NDArray[np.float32], npt.NDArray[np.uint32]]] = []
    for mesh in info["meshes"]:
        nv, nt = int(mesh["vertices"]), int(mesh["triangles"])
        pos = np.frombuffer(data, dtype="<i2", count=nv * 3, offset=offset).reshape(-1, 3)
        offset += nv * 6 + (-(nv * 6) % 4)
        idx = np.frombuffer(data, dtype="<u4", count=nt * 3, offset=offset).reshape(-1, 3)
        offset += nt * 12
        out.append(((pos * info["step"]).astype(np.float32), idx.astype(np.uint32)))
    return info, out


BOM: dict[str, str] = {
    "zero2w": "Raspberry Pi Zero 2 W mit angelöteter Stiftleiste",
    "pi4": "Raspberry Pi 4 (2 GB reichen)",
}


def _readme(model: CaseModel, files: list[str], url: str | None) -> str:
    cfg = model.config
    multi = cfg.colors == "multi"
    labels = {p.key: p.label for p in model.pieces}

    ears = PLURAL.get(labels.get("ear_left", ""), "Ohren")

    def colour(role: Role) -> str:
        return PALETTE[cfg.color_key(role)][0]

    lines = [
        title(model.config),
        "=" * len(title(model.config)),
        "",
        "Druckvorlage für die Myboxi, erzeugt mit „Box gestalten“" + (f":\n{url}" if url else "."),
        "",
        "DATEIEN",
        *[f"  {name}" for name in files],
        "",
        "DRUCKEN",
        "  Material: PETG (robust, verträgt die Wärme des Pi). PLA geht für Pi Zero 2 W auch.",
        "  Schicht 0,2 mm, 4 Wände, 15 % Füllung, ohne Stützmaterial.",
        "  Alle Teile liegen schon richtig auf der Platte: den Korpus mit der Oberseite nach",
        "  unten, die Front mit der Sichtseite nach unten.",
        "  Figurensockel: Druckpause bei 2,2 mm, NFC-Tag (25 mm, NTAG213) einlegen, weiter.",
    ]
    if cfg.form == "kuschel":
        return "\n".join(lines[:-3] + _kuschel_readme(model, colour)) + "\n"
    if multi:
        lines += [
            "",
            "MEHRFARBIG (z. B. Snapmaker U1, Orca/Snapmaker Orca)",
            f"  Snapmaker U1: die Dateien in {U1_FOLDER}/ in Snapmaker Orca öffnen. Die Farben je",
            "  Kopf und die Einstellungen (0,4-mm-Düse, 0,20 mm Standard, Snapmaker PLA Basic)",
            "  sind gesetzt; Filamente bei Bedarf an die eingelegten anpassen (PETG empfohlen).",
            "  Die 3MF-Dateien ordnen die Teile den Köpfen zu:",
            f"    Kopf 1: {labels['body']}, {labels['base']} – {colour('body')}",
            f"    Kopf 2: {labels['front']}"
            + (f", {labels['speaker_ring']}" if "speaker_ring" in labels else "")
            + ", Felder am Korpus – "
            + colour("front"),
            "    Kopf 3: Einlagen (Name, Symbole, Figurenring) und Figurensockel – "
            + colour("accent"),
            *([f"    Kopf 4: {labels['snout']} – {colour('muzzle')}"] if "snout" in labels else []),
            "  Ohne Mehrfarbdrucker: Einlagen-Teile löschen, die Gravur bleibt sichtbar.",
        ]
    if model.layout.stereo:
        return "\n".join(lines + _stereo_readme(model)) + "\n"
    lines += [
        "",
        "STÜCKLISTE",
        f"  {BOM[cfg.board]}",
        "  NFC-Modul PN532 V3 (I2C), NFC-Tags NTAG213/215",
        "  I2S-Verstärker MAX98357A",
        f"  Lautsprecher {cfg.speaker} mm, 3 W, 4 Ohm",
        f"  4 Taster {cfg.button} mm (Einbau, schließend)",
        "  USB-C-Einbaubuchse mit Kabel zum Pi"
        + (" und Powerbank (10 000 mAh, 93 x 61 x 23 mm)" if cfg.power == "powerbank" else ""),
        "  4 Schrauben M3 x 10 (Boden), 3 Schrauben M2,5 x 6 (Lautsprecherring),",
        "  4 Schrauben M2,5 x 6 (Pi)"
        + ("; Gewindeeinsätze M3 und M2,5" if cfg.fastening == "insert" else ", selbstschneidend"),
        "",
        "ZUSAMMENBAU" + ("" if "snout" in labels else " (ohne Kleber)"),
        "  1. Lautsprecher in die Front legen, Lautsprecherring aufschrauben.",
        "  2. NFC-Modul von unten in den Rahmen unter der Figurenmarke drücken (rastet ein).",
        "  3. Taster oben einsetzen und verschrauben, USB-C-Buchse hinten einschrauben.",
        "  4. Pi auf den Boden schrauben. Verstärker von oben in seinen Halter schieben:",
        "     die Platine klemmt in den Schlitzen.",
        "  5. Verkabeln (Pins: https://github.com/benhartwich/myboxi/blob/main/docs/hardware.md)",
        "     und die Kabel mit kleinen Kabelbindern an den Haltern auf dem Boden bündeln,",
        "     damit beim Schließen nichts eingeklemmt wird."
        + (
            "\n     Powerbank mit einem Klettband durch die Schlitze festzurren."
            if cfg.power == "powerbank"
            else ""
        ),
        "  6. Front von unten in die Schienen hinter dem Fenster schieben.",
        "  7. Boden einsetzen und mit 4 Schrauben M3 festschrauben.",
        *(
            [
                f"  8. {ears} oben in die Schlitze und die Schnauze in die Vertiefung",
                "     auf der Front kleben (2K-Kleber oder Sekundenkleber-Gel). Die Schnauze",
                "     hat eigene Tonlöcher; hinter ihr ist die Front offen. Gut trocknen",
                "     lassen und prüfen, dass alles fest sitzt, bevor ein Kind damit spielt.",
            ]
            if "snout" in labels
            else []
        ),
        "",
        'Ohne Löten: Pi Zero 2 W mit vorgelöteter Stiftleiste ("WH") kaufen, Taster mit',
        "Anschlusslitzen, Dupont-Kabel Buchse/Buchse 20 cm. Beim PN532 liegt die Stiftleiste",
        "oft lose bei; es gibt Module mit fertig eingelöteter Leiste.",
        "",
        "Maße vor dem Druck mit den eigenen Teilen vergleichen: Taster, USB-C-Buchse und",
        "Lautsprecher unterscheiden sich je nach Händler. Anleitung und Maße:",
        "https://github.com/benhartwich/myboxi/blob/main/docs/gehaeuse.md",
        "",
        "LIZENZ",
        "  Druckdateien: CC BY-SA 4.0 (Namensnennung: Myboxi, myboxi.eu).",
        "  Generator: GPL-3.0-or-later, https://github.com/benhartwich/myboxi",
        f"  Die Druckeinstellungen in {U1_FOLDER}/ stammen aus den Profilen von Snapmaker Orca",
        "  (AGPL-3.0).",
        "",
        f"Generator {GENERATOR_VERSION} · Konfiguration {cfg.digest()[:12]}",
    ]
    return "\n".join(lines) + "\n"


def _stereo_readme(model: CaseModel) -> list[str]:
    cfg = model.config
    return [
        "",
        "STÜCKLISTE",
        f"  {BOM['pi4']}",
        "  NFC-Modul PN532 V3 (I2C), NFC-Tags NTAG213/215",
        "  2 Lautsprecher Visaton FRS 5 X (8 Ohm)",
        "  Mikrofon-Platine reSpeaker XVF3800 (USB, Ø 100 mm) als Soundkarte",
        "  Analoger Stereo-Verstärker PAM8403 als Modul mit Klinkenbuchse, Schraubklemmen und",
        "  USB-Stromanschluss (Platz bis 45 x 26 x 22 mm)",
        "  Abgewinkeltes USB-C-Kabel (Mikrofon zum Pi) und abgewinkeltes Klinkenkabel",
        "  4 Arcade-Taster 24 mm (mit fertig gecrimpten Kabeln)",
        "  USB-C-Einbaubuchse rund (Gewinde M20) mit Kabel zum Pi",
        "  4 Schrauben M3 x 10 (Boden), 8 Schrauben M2,5 x 8 (Lautsprecherkammern),",
        "  4 Schrauben M2,5 x 6 (Pi)"
        + ("; Gewindeeinsätze M3 und M2,5" if cfg.fastening == "insert" else ", selbstschneidend"),
        "  Etwas Füllwatte für die Lautsprecherkammern, Heißkleber oder Knete",
        "",
        "ZUSAMMENBAU",
        "  1. Lautsprecher von hinten in die Ringe der Front legen, die Laschen waagrecht.",
        "     Kabel anschließen und durch das Loch unten in der Kammer führen. Kammer mit",
        "     einer Handvoll Füllwatte (locker) aufsetzen und mit je 4 Schrauben M2,5",
        "     festschrauben; sie drückt den Lautsprecher an. Kabelloch mit Heißkleber oder",
        "     Knete abdichten.",
        "  2. NFC-Modul von unten in den Rahmen unter der Figurenmarke drücken (rastet ein).",
        "  3. Mikrofon-Platine mit der Logo-Seite nach oben und den Buchsen nach hinten",
        "     zwischen die drei Haken unter der Oberseite drücken (rastet ein). Die",
        "     Mikrofone liegen dann unter den vier Lochgruppen.",
        "  4. Taster oben einsetzen und verschrauben, USB-C-Buchse hinten einschrauben.",
        "     Passt das Gewinde nicht durch das Loch (20 mm), mit einem Stufenbohrer",
        "     aufbohren.",
        "  5. Pi auf den Boden schrauben, den Verstärker mit Kabelbindern oder",
        "     doppelseitigem Klebeband auf die Fläche vorn rechts setzen.",
        "  6. Verkabeln (https://github.com/benhartwich/myboxi/blob/main/docs/hardware.md):",
        "     Mikrofon per USB an den Pi, Klinke vom Mikrofon zum Verstärker, Verstärker per",
        "     USB mit Strom versorgen, Lautsprecher an die Schraubklemmen. Kabel mit kleinen",
        "     Kabelbindern an den Haltern bündeln.",
        "  7. Front samt Kammern von unten in die Schienen hinter dem Fenster schieben.",
        "  8. Boden einsetzen und mit 4 Schrauben M3 festschrauben.",
        "",
        "Maße vor dem Druck mit den eigenen Teilen vergleichen (Anleitung und Maße:",
        "https://github.com/benhartwich/myboxi/blob/main/docs/gehaeuse.md).",
        "",
        "LIZENZ",
        "  Druckdateien: CC BY-SA 4.0 (Namensnennung: Myboxi, myboxi.eu).",
        "  Generator: GPL-3.0-or-later, https://github.com/benhartwich/myboxi",
        f"  Die Druckeinstellungen in {U1_FOLDER}/ stammen aus den Profilen von Snapmaker Orca",
        "  (AGPL-3.0).",
        "",
        f"Generator {GENERATOR_VERSION} · Konfiguration {cfg.digest()[:12]}",
    ]


def _kuschel_readme(model: CaseModel, colour: Callable[[Role], str]) -> list[str]:
    cfg = model.config
    multi = cfg.colors == "multi"
    fixing = "; Gewindeeinsätze M3 und M2,5" if cfg.fastening == "insert" else ", selbstschneidend"
    lines = [
        "  Alle Teile liegen schon richtig auf der Platte: den Korpus und den Teller mit der",
        "  Oberseite nach unten, die Tastenkappen auf ihrem Kragen (das Polster oben), die",
        "  Lautsprecherkammern mit der offenen Seite nach oben. Keine Stützen nötig.",
        "  Fuzzy Skin (Stoff-Optik): nur für den Korpus einschalten, Modus „Kontur“ (nur",
        "  Außenwände), z. B. Dicke 0,3 mm, Punktabstand 0,8 mm. Kappen und Teller bleiben",
        "  glatt. Ohne Fuzzy Skin sieht der Würfel glatt und matt aus. Der Name ist in den",
        "  Korpus eingeprägt (Korpusfarbe); bei Fuzzy Skin wird er etwas weicher.",
        "  Figurensockel: Druckpause bei 2,2 mm, NFC-Tag (25 mm, NTAG213) einlegen, weiter.",
    ]
    if multi:
        lines += [
            "",
            "MEHRFARBIG (z. B. Snapmaker U1, Orca/Snapmaker Orca)",
            f"  Snapmaker U1: die Dateien in {U1_FOLDER}/ in Snapmaker Orca öffnen.",
            "    Kopf 1: Korpus, Boden, Tastenhalter, Halter NFC-Modul, Lautsprecherkammern – "
            + colour("body"),
            f"    Kopf 2: Tastenkappen und Teller – {colour('front')}",
            "    Kopf 3: Einlagen (Symbole, Ring am Teller) und Figurensockel – "
            + colour("accent"),
            "  Ohne Mehrfarbdrucker: Einlagen-Teile löschen, die Gravur bleibt sichtbar.",
        ]
    lines += [
        "",
        "STÜCKLISTE",
        f"  {BOM['pi4']}",
        "  NFC-Modul PN532 V3 (I2C), NFC-Tags NTAG213/215",
        "  2 Lautsprecher Visaton FRS 5 X (8 Ohm)",
        "  Mikrofon-Platine reSpeaker XVF3800 (USB, Ø 100 mm) als Soundkarte",
        "  Verstärker PAM8403, kleine Platine HW-104 (etwa 21 x 18 mm, wird angelötet)",
        "  Klinkenkabel 3,5 mm (ein Ende abschneiden), abgewinkeltes USB-C-Kabel",
        "  4 Drucktaster 16 mm (Bauart R13-507)",
        "  USB-C-Einbaubuchse rund (Gewinde M20) mit Kabel zum Pi",
        "  Schrauben M3: 4 x 10 (Boden), 6 x 8 (Tastenhalter), 4 x 8 (Lautsprecher)",
        "  Schrauben M2,5: 8 x 8 (Lautsprecherkammern), 4 x 6 (Pi), 2 x 6 (Halter NFC-Modul)"
        + fixing,
        "  Moosgummi 1-2 mm (Dichtung unter den Lautsprechern, Ringe für die Mikrofone),",
        "  etwas Füllwatte, Heißkleber",
        "",
        "ZUSAMMENBAU (alles von unten, der Korpus liegt kopfüber)",
        "  1. Tastenkappen von innen in ihre Öffnungen legen. Der Kragen hält sie fest, sie",
        "     lassen sich von außen nicht herausziehen.",
        "  2. Taster in die Tastenhalter stecken (Ring oben, Mutter unten) und die Halter mit",
        "     M3 x 8 an die Pfosten schrauben. Klemmt eine Taste oder löst sie von selbst aus,",
        "     dünne Scheiben unter den Halter legen (siehe Tasten-Teststück).",
        "  3. Teller von innen in sein Loch setzen, NFC-Modul mit der Antenne nach oben hinein",
        "     legen (Stecker zur Mitte), den Halter darüber und mit 2 Schrauben M2,5 x 6",
        "     festschrauben. Er drückt Modul und Teller an.",
        "  4. Mikrofon-Platine mit der Logo-Seite nach oben und den Buchsen nach hinten",
        "     zwischen die drei Haken drücken. Vorher auf jedes Mikrofon einen Moosgummi-Ring",
        "     legen, damit die Röhrchen von oben dicht aufliegen.",
        "  5. Lautsprecher mit einem Moosgummi-Ring auf die Sitze an den Seitenwänden legen,",
        "     Laschen waagrecht, mit je 2 Schrauben M3 x 8 festschrauben. Kabel anlöten, durch",
        "     das Loch der Kammer führen, Kammer mit etwas Füllwatte aufsetzen und mit 4",
        "     Schrauben M2,5 festschrauben, Kabelloch mit Heißkleber abdichten.",
        "  6. USB-C-Buchse hinten einschrauben (Mutter Ø 30, von Hand oder mit der Zange).",
        "  7. Pi auf den Boden schrauben, den Verstärker in die kleine Wanne kleben.",
        "  8. Verkabeln (https://github.com/benhartwich/myboxi/blob/main/docs/hardware.md):",
        "     Mikrofon per USB an den Pi. Klinke vom Mikrofon an L, G, R des Verstärkers,",
        "     5V +/- vom Pi (Pin 2 und 6), Lautsprecher an L OUT und R OUT. Den Minuspol der",
        "     Lautsprecher nie mit GND verbinden.",
        "  9. Boden einsetzen und mit 4 Schrauben M3 x 10 festschrauben.",
        "",
        "Maße vor dem Druck mit den eigenen Teilen vergleichen (Anleitung und Maße:",
        "https://github.com/benhartwich/myboxi/blob/main/docs/gehaeuse.md).",
        "",
        "LIZENZ",
        "  Druckdateien: CC BY-SA 4.0 (Namensnennung: Myboxi, myboxi.eu).",
        "  Generator: GPL-3.0-or-later, https://github.com/benhartwich/myboxi",
        f"  Die Druckeinstellungen in {U1_FOLDER}/ stammen aus den Profilen von Snapmaker Orca",
        "  (AGPL-3.0).",
        "",
        f"Generator {GENERATOR_VERSION} · Konfiguration {cfg.digest()[:12]}",
    ]
    return lines


def bundle_zip(model: CaseModel, url: str | None = None) -> bytes:
    """Everything for printing: 3MF per plate, STL per part, configuration and a German readme."""
    stem = file_stem(model.config)
    entries: list[tuple[str, str | bytes]] = []
    plates = threemf(model)
    for folder, files_ in (("", plates), (f"{U1_FOLDER}/", threemf(model, u1=True))):
        for i, data in enumerate(files_):
            name = f"{stem}.3mf" if len(plates) == 1 else f"{stem}-platte-{i + 1}.3mf"
            entries.append((folder + name, data))
    for p in model.pieces:
        entries.append((f"stl/{stem}-{p.key}.stl", stl(p.printed(p.solid), p.label)))
        if not p.inlay.is_empty():
            entries.append((f"stl/{stem}-{p.key}-einlage.stl", stl(p.printed(p.inlay), p.label)))
        if not p.panel.is_empty():
            entries.append((f"stl/{stem}-{p.key}-felder.stl", stl(p.printed(p.panel), p.label)))
    config = {
        "generator": GENERATOR_VERSION,
        "digest": model.config.digest(),
        "config": model.config.model_dump(mode="json"),
    }
    if url:
        config["url"] = url
    entries.append(("konfiguration.json", json.dumps(config, indent=2, ensure_ascii=False) + "\n"))
    files = [name for name, _ in entries]
    entries.insert(0, ("LIESMICH.txt", _readme(model, files, url)))
    return zip_bytes(entries)
