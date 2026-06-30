"""Helpers de parseo y normalización."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from .constants import SPA_TO_ENG_MONTH


def normalize_nameplate(name) -> str:
    """Normaliza un nameplate para comparación exacta.

    - Convierte a str
    - Strip y colapsa espacios internos
    - Pasa a MAYÚSCULAS
    """
    if not isinstance(name, str):
        return ""
    return re.sub(r"\s+", " ", name).strip().upper()


def parse_cycle_start_month(cycle: str) -> Optional[int]:
    """Devuelve el índice 1-12 del primer mes a modificar según el ciclo.

    Ejemplos:
        '1+11'         -> 2  (FEB)
        '2+10 CLOSING' -> 3  (MAR)
        '4+8 CLOSING'  -> 5  (MAY)
        '12+0'         -> 13 -> None (no hay meses por modificar)
    """
    if not isinstance(cycle, str):
        return None
    m = re.match(r"\s*(\d+)\s*\+\s*\d+", cycle)
    if not m:
        return None
    start = int(m.group(1)) + 1
    return start if 1 <= start <= 12 else None


def parse_aap_column(col) -> Optional[Tuple[int, str]]:
    """Parsea una columna del AAP tipo 'Ene-26' o 'Feb-2027'.

    Returns
    -------
    (year_int, eng_month_3letter) o None si la columna no cumple el patrón.
    Ejemplos:
        'Ene-26'   -> (2026, 'JAN')
        'Dic-2019' -> (2019, 'DEC')
    """
    if col is None:
        return None
    s = str(col).strip()
    m = re.match(r"^([A-Za-zñÑ]{3,})\s*-\s*(\d{2,4})$", s)
    if not m:
        return None
    prefix = m.group(1).upper()[:3]
    if prefix not in SPA_TO_ENG_MONTH:
        return None
    yr = int(m.group(2))
    year = 2000 + yr if yr < 100 else yr
    return year, SPA_TO_ENG_MONTH[prefix]


def detect_aap_years(aap_columns: List) -> List[int]:
    """Devuelve la lista ordenada de años distintos encontrados en el header.

    Ejemplo: columnas Ene-19..Dic-27 -> [2019, 2020, ..., 2027]
    """
    years = set()
    for col in aap_columns:
        parsed = parse_aap_column(col)
        if parsed is not None:
            years.add(parsed[0])
    return sorted(years)


def build_aap_month_map(aap_columns: List) -> Dict[Tuple[int, str], str]:
    """Diccionario { (year, eng_month): nombre_de_columna_aap }.

    Soporta AAPs con uno o varios años en el header. Sirve para localizar
    el valor exacto del AAP a partir del par (YEAR, mes inglés) del OUTPUT.

    Ejemplo:
        {(2026, 'JAN'): 'Ene-26', (2026, 'FEB'): 'Feb-26',
         (2027, 'JAN'): 'Ene-27', ...}
    """
    mapping: Dict[Tuple[int, str], str] = {}
    for col in aap_columns:
        parsed = parse_aap_column(col)
        if parsed is not None:
            mapping[parsed] = col
    return mapping


# ---------------------------------------------------------------------------
# Retro-compatibilidad: alias para detectar el "año principal" del AAP
# (el más reciente). Se mantiene por si algún script externo lo usaba.
# ---------------------------------------------------------------------------

def detect_aap_year(aap_columns: List) -> Optional[int]:
    """Devuelve el año MÁS RECIENTE encontrado en las columnas del AAP."""
    years = detect_aap_years(aap_columns)
    return years[-1] if years else None