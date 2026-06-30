"""
aap_filler
==========
Paquete para distribuir los valores del AAP sobre la línea REGISTRATION
del archivo OUTPUT, proporcionalmente a la línea RETAIL SALES por TRIM.

Soporta AAPs con múltiples años (ej. Ene-19 ... Dic-27). El corte de
qué se actualiza y qué no se determina por (FILE_YEAR, CYCLE) del OUTPUT.

API pública:
    process_files(output_path, aap_path, out_path, ...)
    fill_output(output_df, aap_df, aap_month_map, aap_years, ...)
"""

from .constants import (
    DEFAULT_REGISTRATIONS_PARAM,
    DEFAULT_RETAIL_PARAM,
    MONTH_ORDER,
    SPA_TO_ENG_MONTH,
)
from .core import fill_output, process_files
from .helpers import detect_aap_years, build_aap_month_map

__all__ = [
    "process_files",
    "fill_output",
    "detect_aap_years",
    "build_aap_month_map",
    "DEFAULT_REGISTRATIONS_PARAM",
    "DEFAULT_RETAIL_PARAM",
    "MONTH_ORDER",
    "SPA_TO_ENG_MONTH",
]

__version__ = "1.1.0"
