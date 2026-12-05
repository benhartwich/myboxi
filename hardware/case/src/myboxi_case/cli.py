"""myboxi-case: build print files, render previews and run the checks from the command line.

Options are given as key=value, the same keys as in the configurator URL, e.g.
    myboxi-case build form=bear name=Mia color_body=braun --out mia.zip
    myboxi-case figure shape=heart top=bricks name=Mia --out mia-figur.zip   (or .png)
    myboxi-case keytest --out tasten-test.zip   (or .png)
"""

from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from myboxi_case.build import build
from myboxi_case.checks import check
from myboxi_case.config import CaseConfig, Form
from myboxi_case.export import bundle_zip
from myboxi_case.layout import LayoutError
from myboxi_case.render import assembled, render


def _config(pairs: list[str]) -> CaseConfig:
    query: dict[str, str] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep:
            raise SystemExit(f"expected key=value, got {pair!r}")
        query[key] = value
    try:
        return CaseConfig.from_query(query)
    except ValidationError as exc:
        raise SystemExit(str(exc)) from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="myboxi-case", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("build", help="write the ZIP with 3MF, STL and instructions")
    p.add_argument("options", nargs="*")
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("render", help="write a PNG preview")
    p.add_argument("options", nargs="*")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--inside", action="store_true", help="show the bought parts")
    p.add_argument("--explode", type=float, default=0.0)
    p.add_argument("--size", default="800x600")
    p = sub.add_parser("check", help="run the checks (all supported combinations with --all)")
    p.add_argument("options", nargs="*")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("figure", help="a figure base: ZIP (print files) or PNG, by --out suffix")
    p.add_argument("options", nargs="*")
    p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("keytest", help="key test piece: ZIP (print files) or PNG, by --out suffix")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--explode", type=float, default=0.0)
    args = parser.parse_args(argv)

    if args.command == "figure":
        return _figure(args.options, args.out)
    if args.command == "keytest":
        from myboxi_case import keytest

        data = keytest.preview(args.explode) if args.out.suffix == ".png" else keytest.bundle_zip()
        args.out.write_bytes(data)
        return 0
    if args.command == "check" and args.all:
        return _check_all()
    cfg = _config(args.options)
    try:
        model = build(cfg)
    except LayoutError as exc:
        print(exc, file=sys.stderr)
        return 2
    match args.command:
        case "build":
            args.out.write_bytes(bundle_zip(model))
        case "render":
            w, _, h = args.size.partition("x")
            items = assembled(model, inside=args.inside, explode=args.explode)
            args.out.write_bytes(render(items, size=(int(w), int(h))))
        case _:
            issues = check(model)
            for issue in issues:
                print(issue)
            return 1 if issues else 0
    return 0


def _figure(pairs: list[str], out: Path) -> int:
    from myboxi_case import figures

    query: dict[str, str] = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        query[key] = value
    try:
        model = figures.build_figure(figures.FigureConfig.from_query(query))
    except (ValidationError, figures.FigureError) as exc:
        print(exc, file=sys.stderr)
        return 2
    if out.suffix == ".png":
        out.write_bytes(figures.png(model))
    else:
        out.write_bytes(figures.bundle_zip(model))
    return 0


def _check_all() -> int:
    failed = 0
    tried = 0
    seen: set[str] = set()
    for form, board, power, grille, speaker, button in itertools.product(
        get_args(Form), ("zero2w", "pi4"), ("usbc", "powerbank"),
        ("dots", "stars", "hearts", "lines"), (40, 50, 57), (16, 24),
    ):  # fmt: skip
        cfg = CaseConfig.model_validate(
            {"form": form, "board": board, "power": power, "grille": grille,
             "speaker": speaker, "button": button, "name": "Großmama Ölçü"}
        )  # fmt: skip
        if cfg.canonical_json() in seen:  # fixed parts: many choices give the same case
            continue
        seen.add(cfg.canonical_json())
        try:
            model = build(cfg)
        except LayoutError:
            continue
        tried += 1
        issues = check(model)
        if issues:
            failed += 1
            print(cfg.query(), *issues, sep="\n  ")
    print(f"{tried} combinations, {failed} with issues")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
