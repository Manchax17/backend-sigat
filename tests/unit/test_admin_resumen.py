"""Pruebas unitarias para GET /api/v1/admin/resumen."""

import os
from datetime import UTC, datetime
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from pydantic import SecretStr

from sigat_api.api.fabricas import servicio_auditoria, servicio_predios, servicio_usuarios
from sigat_api.compartido.tipos import Cliente, RolCodigo
from sigat_api.config import Configuracion
from sigat_api.infra.seguridad.tokens import ServicioTokens
from sigat_api.modules.auditoria.esquemas import EntradaAuditoria


def _token(rol: RolCodigo, usua_id: int = 1) -> str:
    cfg = Configuracion(jwt_secreto=SecretStr(os.environ["SIGAT_JWT_SECRETO"]))
    token, _ = ServicioTokens(cfg).emitir_acceso(usua_id, rol, None, Cliente.WEB)
    return token


def _preparar(cliente: TestClient) -> dict[str, AsyncMock]:
    mocks: dict[str, AsyncMock] = {}
    for fabrica in (servicio_usuarios, servicio_predios, servicio_auditoria):
        mocks[fabrica.__name__] = AsyncMock()
        cliente.app.dependency_overrides[fabrica] = lambda m=mocks[fabrica.__name__]: m
    return mocks


def test_admin_resumen_devuelve_datos_reales(cliente: TestClient) -> None:
    mocks = _preparar(cliente)
    mocks["servicio_usuarios"].resumen_admin.return_value = (12, 4)
    mocks["servicio_predios"].resumen_admin.return_value = {
        "predios": 3,
        "trampas": 24,
        "programa_activo": True,
        "tiene_umbral": True,
    }
    mocks["servicio_auditoria"].recientes.return_value = [
        EntradaAuditoria(
            bita_id=10,
            bita_t_registro=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
            usua_id=1,
            usuario="admin.uno",
            bita_tabla="usuario",
            bita_registro="5",
            bita_accion="INSERT",
            categoria="Usuarios",
            resumen="Creación en usuario · #5",
            detalle=None,
        )
    ]

    r = cliente.get(
        "/api/v1/admin/resumen", headers={"Authorization": f"Bearer {_token(RolCodigo.ADMINISTRADOR)}"}
    )

    assert r.status_code == 200
    datos = r.json()
    assert datos["usuarios_activos"] == 12
    assert datos["roles"] == 4
    assert datos["trampas"] == 24
    assert datos["predios"] == 3
    assert len(datos["recientes"]) == 1
    assert datos["recientes"][0]["usuario"] == "admin.uno"
    assert datos["pendientes"] == []
    assert any(s["tono"] == "ok" for s in datos["sistema"])


def test_admin_resumen_bd_vacia_no_falla_y_reporta_pendientes(cliente: TestClient) -> None:
    mocks = _preparar(cliente)
    mocks["servicio_usuarios"].resumen_admin.return_value = (0, 4)
    mocks["servicio_predios"].resumen_admin.return_value = {
        "predios": 0,
        "trampas": 0,
        "programa_activo": False,
        "tiene_umbral": False,
    }
    mocks["servicio_auditoria"].recientes.return_value = []

    r = cliente.get(
        "/api/v1/admin/resumen", headers={"Authorization": f"Bearer {_token(RolCodigo.ADMINISTRADOR)}"}
    )

    assert r.status_code == 200
    datos = r.json()
    assert datos["usuarios_activos"] == 0
    assert datos["trampas"] == 0
    assert datos["predios"] == 0
    assert datos["recientes"] == []
    titulos = [p["titulo"] for p in datos["pendientes"]]
    assert any("programa" in t.lower() for t in titulos)
    assert any("umbral" in t.lower() for t in titulos)


def test_admin_resumen_rechaza_no_admin(cliente: TestClient) -> None:
    _preparar(cliente)
    for rol in (RolCodigo.PRODUCTOR, RolCodigo.AGRONOMO_SUPERVISOR, RolCodigo.TECNICO):
        r = cliente.get(
            "/api/v1/admin/resumen", headers={"Authorization": f"Bearer {_token(rol, usua_id=2)}"}
        )
        assert r.status_code == 403
