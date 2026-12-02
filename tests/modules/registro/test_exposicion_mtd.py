"""Cálculo de exposición a partir de lecturas efectivas."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from sigat_api.modules.registro.mtd import ExposicionLectura, exposicion_periodo


def test_intervalos_fraccionarios_y_trampas_distintas() -> None:
    inicio = datetime(2026, 1, 1, tzinfo=UTC)
    lecturas = [
        ExposicionLectura(1, inicio + timedelta(days=3)),
        ExposicionLectura(2, inicio + timedelta(days=1, hours=12)),
        ExposicionLectura(1, inicio + timedelta(days=1)),
    ]
    # Intervalos: 1, 1.5 y 2 días; la trampa 1 se cuenta una sola vez.
    assert exposicion_periodo(inicio, lecturas) == (2, Decimal("1.500"))


def test_sin_lecturas_y_fecha_anterior() -> None:
    inicio = datetime(2026, 1, 1, tzinfo=UTC)
    assert exposicion_periodo(inicio, []) == (0, Decimal("0.000"))
    with pytest.raises(ValueError, match="anterior al inicio"):
        exposicion_periodo(inicio, [ExposicionLectura(1, inicio - timedelta(hours=1))])


def test_lectura_previa_fuera_del_periodo() -> None:
    inicio = datetime(2026, 1, 5, tzinfo=UTC)
    anterior = inicio - timedelta(days=2)
    lectura = ExposicionLectura(1, inicio + timedelta(days=1, hours=12), anterior)
    assert exposicion_periodo(inicio, [lectura]) == (1, Decimal("3.500"))
