"""Lógica principal: lectura, procesamiento y escritura de archivos."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import pandas as pd

from .constants import (
    AUTO_CREATE_NAMEPLATES,
    DEFAULT_REGISTRATIONS_PARAM,
    DEFAULT_RETAIL_PARAM,
    MONTH_ORDER,
)
from .distribution import hamilton_round
from .helpers import (
    build_aap_month_map,
    detect_aap_years,
    normalize_nameplate,
    parse_cycle_start_month,
)


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

def _months_to_update(
    output_year: int,
    file_year: int,
    cycle_start_month: int,
) -> List[str]:
    """Devuelve la lista de meses (en inglés) a actualizar para un (year, ciclo).

    Regla de corte basada en (file_year, cycle_start_month):
        - output_year <  file_year  -> []              (año ya cerrado)
        - output_year == file_year  -> meses >= cycle_start_month
        - output_year >  file_year  -> los 12 meses    (forecast futuro)
    """
    if output_year < file_year:
        return []
    if output_year == file_year:
        return MONTH_ORDER[cycle_start_month - 1:]
    return list(MONTH_ORDER)


def _build_auto_created_row(
    template_row: pd.Series,
    nameplate: str,
    aap_row: pd.Series,
    registrations_param: str,
) -> Dict:
    """Construye una nueva fila REGISTRATION para un nameplate ausente en OUTPUT.

    Toma una fila de OUTPUT como plantilla (para conservar COUNTRY, CHANNEL,
    FILE_YEAR, YEAR, CYCLE, etc.), sobreescribe NAMEPLATE/TRIM/SEGMENT y deja
    los meses inicializados en 0. Los meses se llenarán después en el bucle.
    """
    new_row = template_row.to_dict()
    new_row["NAMEPLATE"] = nameplate
    # TRIM por defecto = mismo nombre del nameplate (al ser fila única
    # de un modelo nuevo, no hay una variante específica).
    new_row["TRIM"] = nameplate
    # Segmento: si el AAP lo trae, úsalo
    if "Segment" in aap_row.index and pd.notna(aap_row["Segment"]):
        new_row["SEGMENT"] = aap_row["Segment"]
    # CONCAT: regenerar para que sea coherente con el nuevo NAMEPLATE/TRIM
    if "CONCAT" in new_row:
        new_row["CONCAT"] = f"{nameplate}-{nameplate}"
    new_row["PARAMETER"] = registrations_param
    # Limpiar meses
    for m in MONTH_ORDER:
        if m in new_row:
            new_row[m] = 0
    return new_row


# ---------------------------------------------------------------------------
# Núcleo: rellenar el DataFrame
# ---------------------------------------------------------------------------

def fill_output(
    output_df: pd.DataFrame,
    aap_df: pd.DataFrame,
    aap_month_map: Dict[Tuple[int, str], str],
    aap_years: List[int],
    registrations_param: str = DEFAULT_REGISTRATIONS_PARAM,
    retail_param: str = DEFAULT_RETAIL_PARAM,
    logger: Optional[logging.Logger] = None,
) -> Tuple[pd.DataFrame, List[str]]:
    """Devuelve ``(df_modificado, lista_de_nameplates_no_encontrados)``.

    El DataFrame retornado tiene la línea REGISTRATION rellenada para cada
    NAMEPLATE del AAP. El corte se determina por (FILE_YEAR, CYCLE):
    todo lo anterior a (file_year, mes X+1) queda intacto; todo lo posterior
    se llena desde el AAP siempre que exista la columna correspondiente
    (year, mes) en su header.
    """
    logger = logger or logging.getLogger("aap_filler")
    reg_norm = registrations_param.strip().upper()
    ret_norm = retail_param.strip().upper()

    df = output_df.copy()
    df["_NP"] = df["NAMEPLATE"].apply(normalize_nameplate)
    df["_P"] = df["PARAMETER"].astype(str).str.strip().str.upper()

    adf = aap_df.copy()
    adf["_NP"] = adf["Nameplate"].apply(normalize_nameplate)

    out_nps = set(df["_NP"].unique())
    unmatched: List[str] = []

    if "FILE_YEAR" not in df.columns:
        raise ValueError("La columna 'FILE_YEAR' es obligatoria en OUTPUT.")

    # Combinaciones únicas (file_year, year, cycle) presentes en OUTPUT
    triples = (
        df[["FILE_YEAR", "YEAR", "CYCLE"]]
        .drop_duplicates()
        .sort_values(by=["FILE_YEAR", "YEAR", "CYCLE"])
        .values.tolist()
    )
    logger.info(
        "Años AAP disponibles: %s | combinaciones (file_year, year, cycle) en OUTPUT: %d",
        aap_years, len(triples),
    )

    cells_updated = 0
    auto_create_norm = {normalize_nameplate(n) for n in AUTO_CREATE_NAMEPLATES}
    new_rows_buffer: List[Dict] = []

    for _, aap_row in adf.iterrows():
        np_norm = aap_row["_NP"]
        original_np = aap_row["Nameplate"]
        if not np_norm:
            continue

        # ----- Si el nameplate no existe pero está en la lista de auto-creación,
        #       crear una fila REGISTRATION por cada (file_year, year, cycle)
        #       cuya combinación tenga meses por actualizar y exista en el AAP.
        if np_norm not in out_nps:
            if np_norm in auto_create_norm:
                created_for_triples = 0
                for file_year, year, cycle in triples:
                    start_idx = parse_cycle_start_month(str(cycle))
                    if start_idx is None:
                        continue
                    months = _months_to_update(int(year), int(file_year), start_idx)
                    if not months or int(year) not in aap_years:
                        continue

                    # Plantilla: cualquier fila existente de (file_year, year, cycle)
                    tpl_mask = (
                        (df["FILE_YEAR"] == file_year)
                        & (df["YEAR"] == year)
                        & (df["CYCLE"] == cycle)
                    )
                    tpl_rows = df[tpl_mask]
                    if tpl_rows.empty:
                        continue

                    new_row = _build_auto_created_row(
                        template_row=tpl_rows.iloc[0],
                        nameplate=original_np,
                        aap_row=aap_row,
                        registrations_param=registrations_param,
                    )
                    # Llenar meses con el valor del AAP (TRIM único, no hay reparto)
                    for eng_month in months:
                        aap_col = aap_month_map.get((int(year), eng_month))
                        if aap_col is None:
                            continue
                        av = aap_row[aap_col]
                        if pd.isna(av):
                            continue
                        try:
                            new_row[eng_month] = int(round(float(av)))
                        except (TypeError, ValueError):
                            continue
                    new_rows_buffer.append(new_row)
                    created_for_triples += 1
                    cells_updated += len(months)

                logger.info(
                    "Auto-creado '%s' (%d filas REGISTRATION)",
                    original_np, created_for_triples,
                )
                # Registrar el nameplate como "existente" por si vuelve a aparecer
                out_nps.add(np_norm)
                continue
            else:
                logger.warning("Nameplate sin coincidencia: '%s'", original_np)
                unmatched.append(original_np)
                continue

        np_cells_updated = 0

        for file_year, year, cycle in triples:
            start_idx = parse_cycle_start_month(str(cycle))
            if start_idx is None:
                logger.warning("Ciclo no parseable '%s'", cycle)
                continue

            months = _months_to_update(int(year), int(file_year), start_idx)
            if not months:
                continue                       # año cerrado para este file_year
            if int(year) not in aap_years:
                continue                       # AAP no contiene ese año

            block = (
                (df["_NP"] == np_norm)
                & (df["FILE_YEAR"] == file_year)
                & (df["YEAR"] == year)
                & (df["CYCLE"] == cycle)
            )
            mask_ret = block & (df["_P"] == ret_norm)
            mask_reg = block & (df["_P"] == reg_norm)
            regs_rows = df[mask_reg]
            ret_rows = df[mask_ret]

            if regs_rows.empty:
                continue
            if ret_rows.empty:
                logger.warning(
                    "Sin RETAIL para %s | file_year=%s year=%s cycle=%s "
                    "(reparto equitativo).",
                    original_np, file_year, year, cycle,
                )

            trims = regs_rows["TRIM"].tolist()

            for eng_month in months:
                aap_col = aap_month_map.get((int(year), eng_month))
                if aap_col is None:
                    continue        # AAP no tiene esa columna específica (year, mes)

                av = aap_row[aap_col]
                if pd.isna(av):
                    continue
                try:
                    av = float(av)
                except (TypeError, ValueError):
                    continue

                # Proporciones según RETAIL del mismo mes
                if not ret_rows.empty and eng_month in ret_rows.columns:
                    retail_by_trim = (
                        ret_rows.set_index("TRIM")[eng_month]
                        .reindex(trims)
                        .fillna(0.0)
                        .astype(float)
                    )
                    total_retail = retail_by_trim.sum()
                else:
                    retail_by_trim = pd.Series(0.0, index=trims)
                    total_retail = 0.0

                if total_retail > 0:
                    proportions = retail_by_trim / total_retail
                else:
                    n = len(trims)
                    if n == 0:
                        continue
                    proportions = pd.Series(1.0 / n, index=trims)

                # Reparto entero: suma == round(av)
                integers = hamilton_round(
                    int(round(av)), proportions, tie_breaker=retail_by_trim
                )
                for trim, value in integers.items():
                    sel = mask_reg & (df["TRIM"] == trim)
                    df.loc[sel, eng_month] = int(value)
                np_cells_updated += len(integers)

        cells_updated += np_cells_updated
        logger.info("Procesado '%s' (%d celdas)", original_np, np_cells_updated)

    logger.info("Total celdas (trim x mes) actualizadas: %d", cells_updated)

    # Concatenar las filas auto-creadas (GMICA, etc.) al DataFrame final
    if new_rows_buffer:
        logger.info("Añadiendo %d fila(s) nueva(s) auto-creada(s).", len(new_rows_buffer))
        df = pd.concat([df, pd.DataFrame(new_rows_buffer)], ignore_index=True)

    return df.drop(columns=["_NP", "_P"]), unmatched


# ---------------------------------------------------------------------------
# API alto nivel: lee, procesa y escribe
# ---------------------------------------------------------------------------

def process_files(
    output_path: Union[str, Path],
    aap_path: Union[str, Path],
    out_path: Union[str, Path],
    registrations_param: str = DEFAULT_REGISTRATIONS_PARAM,
    retail_param: str = DEFAULT_RETAIL_PARAM,
    output_sheet=0,
    aap_sheet=0,
    logger: Optional[logging.Logger] = None,
) -> Tuple[int, List[str]]:
    """Procesa los archivos y escribe el Excel resultante.

    Returns
    -------
    (filas_en_output, lista_unmatched)
    """
    logger = logger or logging.getLogger("aap_filler")
    output_path = Path(output_path)
    aap_path = Path(aap_path)
    out_path = Path(out_path)

    if not output_path.is_file():
        raise FileNotFoundError(f"OUTPUT no encontrado: {output_path}")
    if not aap_path.is_file():
        raise FileNotFoundError(f"AAP no encontrado: {aap_path}")

    logger.info("Leyendo OUTPUT: %s", output_path)
    # Detectar el nombre real de la primera hoja para preservarlo al escribir
    with pd.ExcelFile(output_path) as xls:
        original_sheet_name = (
            output_sheet
            if isinstance(output_sheet, str)
            else xls.sheet_names[int(output_sheet)]
        )
    odf = pd.read_excel(output_path, sheet_name=original_sheet_name)
    logger.info("OUTPUT shape: %s | hoja: '%s'", odf.shape, original_sheet_name)

    logger.info("Leyendo AAP: %s", aap_path)
    adf = pd.read_excel(aap_path, sheet_name=aap_sheet)
    logger.info("AAP shape: %s", adf.shape)

    # Validación de columnas mínimas (incluye FILE_YEAR ahora)
    required = {
        "NAMEPLATE", "TRIM", "FILE_YEAR", "YEAR", "CYCLE", "PARAMETER",
        *MONTH_ORDER,
    }
    missing = required - set(odf.columns)
    if missing:
        raise ValueError(f"Faltan columnas en OUTPUT: {sorted(missing)}")
    if "Nameplate" not in adf.columns:
        raise ValueError("AAP debe contener la columna 'Nameplate'.")

    # Detectar años del AAP y mapeo (year, mes) -> columna real
    month_cols = [c for c in adf.columns if re.search(r"-\d{2,4}$", str(c))]
    years = detect_aap_years(month_cols)
    if not years:
        raise ValueError(
            f"No se pudieron detectar años en las columnas del AAP: {month_cols}"
        )
    month_map = build_aap_month_map(month_cols)
    logger.info("Años AAP: %s | columnas mapeadas: %d", years, len(month_map))

    # Procesar
    filled, unmatched = fill_output(
        output_df=odf,
        aap_df=adf,
        aap_month_map=month_map,
        aap_years=years,
        registrations_param=registrations_param,
        retail_param=retail_param,
        logger=logger,
    )

    # Escribir Excel — UNA sola hoja, con el mismo nombre que tenía el archivo original
    logger.info("Escribiendo: %s (hoja '%s')", out_path, original_sheet_name)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        filled.to_excel(writer, sheet_name=original_sheet_name, index=False)

    if unmatched:
        logger.warning(
            "Nameplates sin coincidencia (%d). Revisar archivo .unmatched.txt.",
            len(unmatched),
        )

    logger.info("Listo ✅")
    return len(filled), unmatched