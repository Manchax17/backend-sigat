"""Validación de acceso y filtros de la serie MTD por especie."""

from datetime import date
from decimal import Decimal

import pytest

from sigat_api.compartido.errores import NoEncontrado, ReglaNegocio
from sigat_api.compartido.tipos import Actor, Cliente, RolCodigo
from sigat_api.modules.concepto.servicio import ServicioConcepto


class RepositorioFalso:
    async def lote_visible(self, usua_id: int, lote_id: int) -> bool:
        return lote_id == 1

    async def serie_especies(self, lote_id: int, desde: date | None, hasta: date | None) -> list[dict]:
        return [
            {
                "peri_id": 4,
                "peri_inicio": date(2026, 1, 1),
                "peri_fin": date(2026, 1, 7),
                "espm_id": 1,
                "especie": "Ceratitis capitata",
                "mtd": Decimal("0.1"),
                "moscas": 2,
                "trampas": 2,
                "dias_exposicion": Decimal("10"),
                "umbral": None,
                "contraste": "sin_umbral",
                "escenario": None,
            }
        ]


async def test_serie_especies_valida_acceso_y_rango() -> None:
    servicio = ServicioConcepto(RepositorioFalso())  # type: ignore[arg-type]
    actor = Actor(usua_id=1, rol=RolCodigo.AGRONOMO_SUPERVISOR, disp_id=None, cliente=Cliente.WEB)
    puntos = await servicio.serie_mtd_especies(actor, 1, None, None)
    assert puntos[0].especie == "Ceratitis capitata"
    with pytest.raises(NoEncontrado):
        await servicio.serie_mtd_especies(actor, 2, None, None)
    with pytest.raises(ReglaNegocio):
        await servicio.serie_mtd_especies(actor, 1, date(2026, 2, 1), date(2026, 1, 1))
