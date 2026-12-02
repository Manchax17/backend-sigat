"""Operaciones de escritura web conservan dispositivo y trazabilidad."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest

from sigat_api.compartido.errores import Prohibido
from sigat_api.compartido.tipos import Actor, Cliente, RolCodigo
from sigat_api.modules.sincronizacion.servicio import RegistradorOperacionesEnLinea


class RepositorioFalso:
    fila: dict[str, Any] | None = None

    async def insertar_operacion(self, fila: dict[str, Any]) -> int:
        self.fila = fila
        return 7


async def test_registra_operacion_de_correccion() -> None:
    repo = RepositorioFalso()
    servicio = RegistradorOperacionesEnLinea(repo)  # type: ignore[arg-type]
    dispositivo = UUID("00000000-0000-0000-0000-000000000001")
    registro = UUID("00000000-0000-0000-0000-000000000002")
    actor = Actor(usua_id=3, rol=RolCodigo.AGRONOMO_SUPERVISOR, disp_id=dispositivo, cliente=Cliente.WEB)
    operacion = await servicio.registrar_operacion_en_linea(
        actor,
        "lectura_trampa",
        "corregir",
        str(registro),
        2,
        {"lect_especimenes": 3},
        datetime(2026, 1, 1, tzinfo=UTC),
    )
    assert operacion == 7
    assert repo.fila is not None
    assert repo.fila["disp_id"] == dispositivo
    assert repo.fila["registro_id"] == registro
    assert repo.fila["clasificacion"] == "correccion"
    assert len(repo.fila["hash"]) == 64


async def test_rechaza_sesion_sin_dispositivo() -> None:
    servicio = RegistradorOperacionesEnLinea(RepositorioFalso())  # type: ignore[arg-type]
    actor = Actor(usua_id=3, rol=RolCodigo.AGRONOMO_SUPERVISOR, disp_id=None, cliente=Cliente.WEB)
    with pytest.raises(Prohibido):
        await servicio.registrar_operacion_en_linea(
            actor, "lectura_trampa", "corregir", str(UUID(int=1)), 2, {}, datetime(2026, 1, 1, tzinfo=UTC)
        )
