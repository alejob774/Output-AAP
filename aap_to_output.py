"""
aap_to_output.py
================
Distribuye los valores mensuales de un archivo AAP (forecast por nameplate)
hacia las líneas REGISTRATIONS del archivo OUTPUT, repartiéndolos
proporcionalmente entre los TRIMs de cada nameplate según la línea RETAIL.

Reglas de negocio
-----------------
1. Se filtra por NAMEPLATE: solo se procesan coincidencias EXACTAS
   (case-insensitive, trimmed) entre AAP y OUTPUT. Los nameplates del AAP
   que no existan en OUTPUT se reportan en un log para revisión manual.
2. La distribución se hace mes a mes, proporcional al valor de la fila RETAIL
   del mismo TRIM/mes. Si el total de RETAIL en un mes es 0, el valor se
   reparte de manera equitativa entre los TRIMs disponibles.
3. Solo se modifican las columnas mensuales POSTERIORES al ciclo:
       Ciclo 1+11  -> desde FEB
       Ciclo 2+10  -> desde MAR
       Ciclo 3+9   -> desde APR
       Ciclo X+Y   -> desde el mes (X+1)
   El sufijo " CLOSING" / " OPENING" se ignora al parsear.
4. Solo se actualizan filas cuyo YEAR coincida con el año del AAP
   (detectado a partir del sufijo de las columnas, ej. "Ene-26" -> 2026).

Uso
---
    python aap_to_output.py OUTPUT_PERU.xlsx tabla_GM_2026_monthly_new.xlsx \
           --out OUTPUT_PERU_FILLED.xlsx

Requisitos: pandas, openpyxl
    pip install pandas openpyxl
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

import pandas as pd


# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

# Mapeo de meses en español (abreviado) -> columnas inglesas en OUTPUT
SPA_TO_ENG_MONTH: Dict[str, str] = {
    "ENE": "JAN", "FEB": "FEB", "MAR": "MAR", "ABR": "APR",
    "MAY": "MAY", "JUN": "JUN", "JUL": "JUL", "AGO": "AUG",
    "SEP": "SEP", "OCT": "OCT", "NOV": "NOV", "DIC": "DEC",
}

# Orden canónico de los meses (1=JAN ... 12=DEC)
MONTH_ORDER: List[str] = [
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
]

# Nombres exactos (mayúsculas) de los PARAMETER que nos interesan en OUTPUT
# Ojo: en OUTPUT_PERU son "REGISTRATION" (singular) y "RETAIL SALES".
PARAM_REGISTRATIONS = "REGISTRATION"
PARAM_RETAIL = "RETAIL SALES"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def setup_logger(verbose: bool = False) -> logging.Logger:
    """Configura un logger simple a consola."""
    logger = logging.getLogger("aap_to_output")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    if not logger.handlers:
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
        logger.addHandler(h)
    return logger


def parse_cycle_start_month(cycle: str) -> int | None:
    """
    Convierte un string de ciclo a índice (1-12) del primer mes a modificar.

    Ejemplos:
        '1+11'         -> 2  (FEB)
        '2+10 CLOSING' -> 3  (MAR)
        '4+8 CLOSING'  -> 5  (MAY)
        '12+0'         -> 13 -> None (no hay meses por modificar)
    """
    if not isinstance(cycle, str):
        return None
    # Capturar el primer entero del ciclo (mes cerrado)
    match = re.match(r"\s*(\d+)\s*\+\s*\d+", cycle)
    if not match:
        return None
    closed_month = int(match.group(1))
    start = closed_month + 1
    if start < 1 or start > 12:
        return None
    return start


def detect_aap_year(aap_columns: List[str]) -> int | None:
    """
    Detecta el año a partir del sufijo de las columnas del AAP.
    Ejemplo: 'Ene-26' -> 2026
    """
    for col in aap_columns:
        m = re.search(r"-(\d{2,4})$", str(col).strip())
        if m:
            yr = int(m.group(1))
            return 2000 + yr if yr < 100 else yr
    return None


def build_aap_month_map(aap_columns: List[str]) -> Dict[str, str]:
    """
    Retorna un diccionario { 'JAN': 'Ene-26', 'FEB': 'Feb-26', ... } para
    mapear meses ingleses del OUTPUT a las columnas reales del AAP.
    """
    mapping: Dict[str, str] = {}
    for col in aap_columns:
        col_str = str(col).strip()
        # Tomar las 3 primeras letras y normalizar
        prefix = col_str.split("-")[0].strip().upper()[:3]
        if prefix in SPA_TO_ENG_MONTH:
            mapping[SPA_TO_ENG_MONTH[prefix]] = col
    return mapping


def normalize_nameplate(name: str) -> str:
    """Normaliza un nameplate para comparación: upper + strip + colapsa espacios."""
    if not isinstance(name, str):
        return ""
    return re.sub(r"\s+", " ", name).strip().upper()


# ---------------------------------------------------------------------------
# Lógica principal
# ---------------------------------------------------------------------------

def fill_output(
    output_df: pd.DataFrame,
    aap_df: pd.DataFrame,
    aap_year: int,
    aap_month_map: Dict[str, str],
    logger: logging.Logger,
) -> Tuple[pd.DataFrame, List[str]]:
    """
    Itera sobre cada nameplate del AAP y rellena las filas REGISTRATIONS
    del OUTPUT proporcionalmente al RETAIL por TRIM.

    Returns
    -------
    (output_df_modificado, lista_de_nameplates_no_encontrados)
    """
    df = output_df.copy()

    # Normalizamos columnas clave
    df["_NP_NORM"] = df["NAMEPLATE"].apply(normalize_nameplate)
    df["_PARAM_NORM"] = df["PARAMETER"].astype(str).str.strip().str.upper()

    aap_df = aap_df.copy()
    aap_df["_NP_NORM"] = aap_df["Nameplate"].apply(normalize_nameplate)

    output_nameplates = set(df["_NP_NORM"].unique())
    unmatched: List[str] = []

    # Distintas combinaciones (YEAR, CYCLE) presentes en OUTPUT para el año AAP
    cycles_in_year = (
        df[df["YEAR"] == aap_year][["YEAR", "CYCLE"]]
        .drop_duplicates()
        .values.tolist()
    )
    logger.info(
        "Año AAP detectado: %d. Ciclos encontrados en OUTPUT para ese año: %s",
        aap_year,
        [c for _, c in cycles_in_year],
    )

    rows_updated_total = 0

    for _, aap_row in aap_df.iterrows():
        np_norm = aap_row["_NP_NORM"]
        original_np = aap_row["Nameplate"]

        if not np_norm:
            continue

        if np_norm not in output_nameplates:
            logger.warning("Nameplate sin coincidencia en OUTPUT: '%s'", original_np)
            unmatched.append(original_np)
            continue

        # Para cada ciclo en el año del AAP, calculamos los meses a actualizar
        for year, cycle in cycles_in_year:
            start_month_idx = parse_cycle_start_month(str(cycle))
            if start_month_idx is None:
                logger.warning(
                    "Ciclo no parseable '%s' (year=%s); se omite.", cycle, year
                )
                continue

            months_to_update = MONTH_ORDER[start_month_idx - 1 :]

            # Subconjunto: ese nameplate, año y ciclo
            mask_block = (
                (df["_NP_NORM"] == np_norm)
                & (df["YEAR"] == year)
                & (df["CYCLE"] == cycle)
            )

            mask_retail = mask_block & (df["_PARAM_NORM"] == PARAM_RETAIL)
            mask_regs = mask_block & (df["_PARAM_NORM"] == PARAM_REGISTRATIONS)

            retail_rows = df[mask_retail]
            regs_rows = df[mask_regs]

            if regs_rows.empty:
                logger.debug(
                    "Sin filas REGISTRATIONS para %s | year=%s | cycle=%s",
                    original_np, year, cycle,
                )
                continue
            if retail_rows.empty:
                logger.warning(
                    "Sin filas RETAIL para %s | year=%s | cycle=%s "
                    "(se repartirá equitativamente).",
                    original_np, year, cycle,
                )

            # TRIMs presentes en REGISTRATIONS (lo que debemos llenar)
            trims_regs = regs_rows["TRIM"].tolist()

            for eng_month in months_to_update:
                aap_col = aap_month_map.get(eng_month)
                if aap_col is None:
                    # El AAP no tiene ese mes, no hay nada que distribuir
                    continue

                aap_value = aap_row[aap_col]
                if pd.isna(aap_value):
                    continue
                try:
                    aap_value = float(aap_value)
                except (TypeError, ValueError):
                    continue

                # Proporciones según RETAIL del mismo mes
                if not retail_rows.empty and eng_month in retail_rows.columns:
                    retail_by_trim = (
                        retail_rows.set_index("TRIM")[eng_month]
                        .reindex(trims_regs)
                        .fillna(0.0)
                        .astype(float)
                    )
                    total_retail = retail_by_trim.sum()
                else:
                    retail_by_trim = pd.Series(0.0, index=trims_regs)
                    total_retail = 0.0

                if total_retail > 0:
                    proportions = retail_by_trim / total_retail
                else:
                    # Reparto equitativo si no hay base RETAIL
                    n = len(trims_regs)
                    proportions = pd.Series(1.0 / n, index=trims_regs) if n else None
                    if proportions is None:
                        continue

                # ----- Reparto entero (método de mayor residuo / Hamilton) -----
                # Garantiza que la suma de enteros == round(aap_value) y
                # asigna las unidades sobrantes a los TRIMs con mayor residuo.
                aap_int = int(round(aap_value))
                raw = proportions * aap_int
                floors = raw.apply(lambda x: int(x // 1)).astype(int)
                remainder = aap_int - int(floors.sum())
                if remainder > 0:
                    # Ordenar por parte fraccionaria desc; desempate por mayor RETAIL
                    frac = (raw - floors)
                    tie_breaker = retail_by_trim.reindex(frac.index).fillna(0.0)
                    order = (
                        pd.DataFrame({"frac": frac, "ret": tie_breaker})
                        .sort_values(by=["frac", "ret"], ascending=[False, False])
                        .index.tolist()
                    )
                    for trim in order[:remainder]:
                        floors[trim] += 1
                elif remainder < 0:
                    # Caso poco común: floors sumaron de más por redondeo de proporciones
                    frac = (raw - floors)
                    order = frac.sort_values(ascending=True).index.tolist()
                    for trim in order[: abs(remainder)]:
                        floors[trim] = max(floors[trim] - 1, 0)

                # Aplicar valores ENTEROS en las filas de REGISTRATIONS
                for trim, val in floors.items():
                    sel = mask_regs & (df["TRIM"] == trim)
                    df.loc[sel, eng_month] = int(val)

                rows_updated_total += len(floors)

        logger.info("Procesado nameplate '%s'", original_np)

    logger.info("Total de celdas (trim x mes) actualizadas: %d", rows_updated_total)

    # Limpieza de columnas auxiliares
    df = df.drop(columns=["_NP_NORM", "_PARAM_NORM"])
    return df, unmatched


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    global PARAM_REGISTRATIONS, PARAM_RETAIL  # noqa: PLW0603

    parser = argparse.ArgumentParser(
        description="Distribuye valores AAP sobre la línea REGISTRATIONS del OUTPUT."
    )
    parser.add_argument("output_file", type=Path, help="Ruta al archivo OUTPUT (.xlsx)")
    parser.add_argument("aap_file", type=Path, help="Ruta al archivo AAP (.xlsx)")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Ruta del Excel resultante (default: <output>_FILLED.xlsx)",
    )
    parser.add_argument(
        "--output-sheet", default=0,
        help="Nombre o índice de hoja en OUTPUT (default: primera hoja)",
    )
    parser.add_argument(
        "--aap-sheet", default=0,
        help="Nombre o índice de hoja en AAP (default: primera hoja)",
    )
    parser.add_argument(
        "--registrations-param",
        default=PARAM_REGISTRATIONS,
        help=f"Texto exacto del PARAMETER de registraciones (default: '{PARAM_REGISTRATIONS}')",
    )
    parser.add_argument(
        "--retail-param",
        default=PARAM_RETAIL,
        help=f"Texto exacto del PARAMETER de retail (default: '{PARAM_RETAIL}')",
    )
    parser.add_argument("-v", "--verbose", action="store_true")

    args = parser.parse_args()
    logger = setup_logger(args.verbose)

    # Permite override desde CLI sin tocar el código
    PARAM_REGISTRATIONS = args.registrations_param.strip().upper()
    PARAM_RETAIL = args.retail_param.strip().upper()
    logger.info(
        "Usando PARAMETER REGISTRATIONS='%s' | RETAIL='%s'",
        PARAM_REGISTRATIONS, PARAM_RETAIL,
    )

    # Validación de archivos
    for p in (args.output_file, args.aap_file):
        if not p.exists():
            logger.error("Archivo no encontrado: %s", p)
            return 1

    out_path = args.out or args.output_file.with_name(
        args.output_file.stem + "_FILLED.xlsx"
    )

    logger.info("Leyendo OUTPUT: %s", args.output_file)
    output_df = pd.read_excel(args.output_file, sheet_name=args.output_sheet)
    logger.info("OUTPUT shape: %s", output_df.shape)

    logger.info("Leyendo AAP: %s", args.aap_file)
    aap_df = pd.read_excel(args.aap_file, sheet_name=args.aap_sheet)
    logger.info("AAP shape: %s", aap_df.shape)

    # Validar columnas mínimas requeridas en OUTPUT
    required_out_cols = {"NAMEPLATE", "TRIM", "YEAR", "CYCLE", "PARAMETER", *MONTH_ORDER}
    missing = required_out_cols - set(output_df.columns)
    if missing:
        logger.error("Faltan columnas en OUTPUT: %s", sorted(missing))
        return 2

    if "Nameplate" not in aap_df.columns:
        logger.error("AAP debe contener la columna 'Nameplate'.")
        return 2

    # Detectar año y mapeo de meses del AAP
    aap_month_cols = [c for c in aap_df.columns if re.search(r"-\d{2,4}$", str(c))]
    aap_year = detect_aap_year(aap_month_cols)
    if aap_year is None:
        logger.error(
            "No se pudo detectar el año del AAP a partir de las columnas: %s",
            aap_month_cols,
        )
        return 3
    aap_month_map = build_aap_month_map(aap_month_cols)
    logger.debug("Mapeo de meses AAP: %s", aap_month_map)

    # Procesar
    filled_df, unmatched = fill_output(
        output_df=output_df,
        aap_df=aap_df,
        aap_year=aap_year,
        aap_month_map=aap_month_map,
        logger=logger,
    )

    # Guardar Excel resultante
    logger.info("Escribiendo resultado en: %s", out_path)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        filled_df.to_excel(writer, sheet_name="OUTPUT", index=False)
        if unmatched:
            pd.DataFrame({"Unmatched_Nameplate": unmatched}).to_excel(
                writer, sheet_name="UNMATCHED", index=False
            )

    # Log adicional en .txt al lado del Excel
    if unmatched:
        log_path = out_path.with_suffix(".unmatched.txt")
        log_path.write_text("\n".join(unmatched), encoding="utf-8")
        logger.warning(
            "Nameplates no encontrados en OUTPUT (%d). Ver hoja 'UNMATCHED' "
            "y archivo %s",
            len(unmatched), log_path,
        )
    else:
        logger.info("Todos los nameplates del AAP fueron encontrados en OUTPUT.")

    logger.info("Listo ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())