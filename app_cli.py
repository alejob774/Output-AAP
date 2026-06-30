
"""
app_cli.py
==========
Wrapper de línea de comandos para el paquete aap_filler.

Uso:
    python app_cli.py OUTPUT_PERU.xlsx tabla_GM_2026_monthly_new.xlsx \
        --out OUTPUT_PERU_FILLED.xlsx -v
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from aap_filler import (
    DEFAULT_REGISTRATIONS_PARAM,
    DEFAULT_RETAIL_PARAM,
    process_files,
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Distribuye valores del AAP sobre la línea REGISTRATION del OUTPUT.",
    )
    p.add_argument("output_file", type=Path, help="Ruta al archivo OUTPUT (.xlsx)")
    p.add_argument("aap_file", type=Path, help="Ruta al archivo AAP (.xlsx)")
    p.add_argument(
        "--out", type=Path, default=None,
        help="Excel resultante (default: <output>_FILLED.xlsx)",
    )
    p.add_argument(
        "--registrations-param", default=DEFAULT_REGISTRATIONS_PARAM,
        help=f"Texto del PARAMETER de registraciones (default: '{DEFAULT_REGISTRATIONS_PARAM}')",
    )
    p.add_argument(
        "--retail-param", default=DEFAULT_RETAIL_PARAM,
        help=f"Texto del PARAMETER de retail (default: '{DEFAULT_RETAIL_PARAM}')",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def main() -> int:
    args = build_parser().parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="[%(levelname)s] %(message)s",
        stream=sys.stdout,
    )

    out_path = args.out or args.output_file.with_name(
        args.output_file.stem + "_FILLED.xlsx"
    )

    try:
        _, unmatched = process_files(
            output_path=args.output_file,
            aap_path=args.aap_file,
            out_path=out_path,
            registrations_param=args.registrations_param,
            retail_param=args.retail_param,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1

    if unmatched:
        out_path.with_suffix(".unmatched.txt").write_text(
            "\n".join(unmatched), encoding="utf-8"
        )
        print(f"⚠  {len(unmatched)} nameplate(s) sin match. Ver hoja UNMATCHED.")

    print(f"Listo ✅  →  {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
