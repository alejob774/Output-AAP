"""Constantes globales del paquete."""

from typing import Dict, List, Set

# Mapeo de meses en español (abreviado) -> columnas inglesas en OUTPUT
SPA_TO_ENG_MONTH: Dict[str, str] = {
    "ENE": "JAN", "FEB": "FEB", "MAR": "MAR", "ABR": "APR",
    "MAY": "MAY", "JUN": "JUN", "JUL": "JUL", "AGO": "AUG",
    "SEP": "SEP", "OCT": "OCT", "NOV": "NOV", "DIC": "DEC",
}

# Orden canónico de los meses (índice 0 = JAN ... 11 = DEC)
MONTH_ORDER: List[str] = [
    "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
    "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
]

# Etiquetas por defecto de PARAMETER en el OUTPUT (en PERU son éstas).
# Para otros países que usen "REGISTRATIONS" / "RETAIL", pasar overrides.
DEFAULT_REGISTRATIONS_PARAM = "REGISTRATION"
DEFAULT_RETAIL_PARAM = "RETAIL SALES"

# Nameplates que SIEMPRE deben crearse en OUTPUT si vienen en el AAP,
# aunque no existan previamente. Comparación case-insensitive y trim.
# Útil para modelos como GMICA (Isuzu) que pueden no estar en el master.
AUTO_CREATE_NAMEPLATES: Set[str] = {"GMICA"}