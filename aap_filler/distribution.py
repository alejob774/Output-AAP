
"""Reparto entero proporcional (método de mayor residuo / Hamilton)."""

from __future__ import annotations

from typing import Optional

import pandas as pd


def hamilton_round(
    total: int,
    proportions: pd.Series,
    tie_breaker: Optional[pd.Series] = None,
) -> pd.Series:
    """Reparte ``total`` enteros entre las claves de ``proportions``.

    - ``proportions`` debe ser una Serie cuyos valores sumen ~1.
    - Garantiza que ``sum(resultado) == total`` y que todos los valores son enteros.
    - Las unidades sobrantes (por truncar floor) se asignan a las claves con mayor
      parte fraccionaria. ``tie_breaker`` (desc) desempata cuando hay fracciones
      iguales (típicamente la magnitud de la base RETAIL).
    """
    raw = proportions * total
    floors = raw.apply(lambda x: int(x // 1)).astype(int)
    remainder = int(total - floors.sum())

    if remainder > 0:
        frac = raw - floors
        if tie_breaker is not None:
            order = (
                pd.DataFrame({"frac": frac,
                              "tie": tie_breaker.reindex(frac.index).fillna(0.0)})
                .sort_values(by=["frac", "tie"], ascending=[False, False])
                .index.tolist()
            )
        else:
            order = frac.sort_values(ascending=False).index.tolist()
        for k in order[:remainder]:
            floors[k] += 1

    elif remainder < 0:
        # Poco común: ocurre si las proporciones suman > 1 por imprecisión
        frac = raw - floors
        order = frac.sort_values(ascending=True).index.tolist()
        for k in order[: abs(remainder)]:
            floors[k] = max(int(floors[k]) - 1, 0)

    return floors
