"""Servicio de auditoría: consulta paginada, filtros, detalle sanitizado y recientes (sin BD)."""

from datetime import UTC, datetime
from typing import Any

import pytest

from sigat_api.compartido.tipos import Actor, Cliente, RolCodigo
from sigat_api.modules.auditoria.servicio import (
    TAMANO_PAGINA,
    CursorInvalido,
    ServicioAuditoria,
)

ADMIN = Actor(usua_id=1, rol=RolCodigo.ADMINISTRADOR, disp_id=None, cliente=Cliente.WEB)


def _fila(
    bita_id: int = 10,
    tabla: str = "usuario",
    accion: str = "UPDATE",
    registro: str = "7",
    usuario: str | None = "admin.uno",
    usua_id: int | None = 1,
    detalle: dict[str, Any] | None = None,
    t: datetime | None = None,
) -> dict[str, Any]:
    return {
        "bita_id": bita_id,
        "bita_t_registro": t or datetime(2026, 12, 1, 14, 30, 0, tzinfo=UTC),
        "usua_id": usua_id,
        "usuario": usuario,
        "bita_tabla": tabla,
        "bita_registro": registro,
        "bita_accion": accion,
        "bita_detalle": detalle,
    }


class RepoAuditoriaFalso:
    def __init__(self, filas: list[dict[str, Any]] | None = None) -> None:
        self.filas: list[dict[str, Any]] = list(filas or [])
        self.llamadas_listar: list[dict[str, Any]] = []
        self.llamadas_recientes: list[int] = []
        self.accesos_registrados: list[tuple[int, str, str, dict[str, Any]]] = []

    async def listar(
        self,
        desde: datetime | None,
        hasta: datetime | None,
        tablas: list[str] | None,
        usua_id: int | None,
        despues_de: tuple[datetime, int] | None,
        limite: int,
        excluir_tablas: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        self.llamadas_listar.append(
            {
                "desde": desde,
                "hasta": hasta,
                "tablas": tablas,
                "excluir_tablas": excluir_tablas,
                "usua_id": usua_id,
                "despues_de": despues_de,
                "limite": limite,
            }
        )
        return self.filas[:limite]

    async def recientes(self, limite: int) -> list[dict[str, Any]]:
        self.llamadas_recientes.append(limite)
        return self.filas[:limite]

    async def registrar_acceso(
        self, usua_id: int, tabla: str, registro: str, detalle: dict[str, Any]
    ) -> None:
        self.accesos_registrados.append((usua_id, tabla, registro, detalle))


def _svc(repo: RepoAuditoriaFalso) -> ServicioAuditoria:
    return ServicioAuditoria(repo)  # type: ignore[arg-type]


@pytest.mark.regla
async def test_listar_traduce_entradas_oculta_detalle_y_deriva_categoria() -> None:
    repo = RepoAuditoriaFalso(
        [
            _fila(bita_id=10, tabla="usuario", accion="INSERT", registro="5", detalle={"nombre": "Ana"}),
            _fila(bita_id=9, tabla="otra_tabla", accion="SYNC", registro="1", usuario=None, usua_id=None),
        ]
    )
    pagina = await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=False, cursor=None)

    assert pagina.siguiente is None
    assert len(pagina.items) == 2
    assert pagina.items[0].categoria == "Usuarios"
    assert pagina.items[0].detalle is None
    assert "usuario" in pagina.items[0].resumen.lower()
    assert pagina.items[1].categoria == "Sistema"
    assert pagina.items[1].usuario is None


@pytest.mark.regla
async def test_listar_filtra_por_categoria_usando_tablas_de_la_categoria() -> None:
    repo = RepoAuditoriaFalso([])
    await _svc(repo).listar(ADMIN, None, None, "Usuarios", 7, con_detalle=False, cursor=None)

    llamada = repo.llamadas_listar[0]
    assert set(llamada["tablas"]) == {"usuario", "persona", "usuario_predio"}
    assert llamada["excluir_tablas"] is None
    assert llamada["usua_id"] == 7


@pytest.mark.regla
async def test_listar_filtra_categoria_sistema_excluyendo_tablas_conocidas() -> None:
    repo = RepoAuditoriaFalso([])
    await _svc(repo).listar(ADMIN, None, None, "Sistema", None, con_detalle=False, cursor=None)

    llamada = repo.llamadas_listar[0]
    assert llamada["tablas"] is None
    assert llamada["excluir_tablas"] is not None
    assert "usuario" in llamada["excluir_tablas"]
    assert "trampa" in llamada["excluir_tablas"]


@pytest.mark.regla
async def test_listar_con_detalle_sanitiza_sensibles_y_registra_acceso_en_personales() -> None:
    repo = RepoAuditoriaFalso(
        [
            _fila(
                bita_id=20,
                tabla="usuario",
                accion="UPDATE",
                registro="7",
                detalle={"correo": "a@b.co", "usua_contrasena_hash": "secreto", "token": "xyz"},
            ),
            _fila(
                bita_id=19,
                tabla="trampa",
                accion="INSERT",
                registro="3",
                detalle={"codigo": "54518-1-001"},
            ),
        ]
    )
    pagina = await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=True, cursor=None)

    assert pagina.items[0].detalle == {"correo": "a@b.co"}
    assert pagina.items[1].detalle == {"codigo": "54518-1-001"}
    assert len(repo.accesos_registrados) == 1
    assert repo.accesos_registrados[0][:3] == (ADMIN.usua_id, "usuario", "7")


@pytest.mark.regla
async def test_listar_con_detalle_no_registra_acceso_recursivo_sobre_accion_acceso() -> None:
    repo = RepoAuditoriaFalso(
        [_fila(bita_id=30, tabla="usuario", accion="ACCESO", registro="7", detalle={"motivo": "consulta"})]
    )
    await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=True, cursor=None)

    assert repo.accesos_registrados == []


@pytest.mark.regla
async def test_listar_paginacion_y_cursor_invalido() -> None:
    filas = [_fila(bita_id=100 - i, registro=str(i)) for i in range(TAMANO_PAGINA + 1)]
    repo = RepoAuditoriaFalso(filas)
    pagina = await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=False, cursor=None)

    assert len(pagina.items) == TAMANO_PAGINA
    assert pagina.siguiente is not None

    await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=False, cursor=pagina.siguiente)
    assert repo.llamadas_listar[-1]["despues_de"] == (
        pagina.items[-1].bita_t_registro,
        pagina.items[-1].bita_id,
    )

    with pytest.raises(CursorInvalido) as error:
        await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=False, cursor="no-valido!!")
    assert error.value.estado_http == 400
    assert error.value.codigo == "CURSOR_INVALIDO"

    # Cursor con int fuera de rango bigint o fecha sin zona horaria -> 400 CURSOR_INVALIDO
    import base64
    import json

    for malo in (
        ["2026-12-01T14:30:00+00:00", 2**63],
        ["2026-12-01T14:30:00+00:00", 0],
        ["2026-12-01", 10],
    ):
        cursor_malo = base64.urlsafe_b64encode(json.dumps(malo).encode()).decode().rstrip("=")
        with pytest.raises(CursorInvalido):
            await _svc(repo).listar(ADMIN, None, None, None, None, con_detalle=False, cursor=cursor_malo)


@pytest.mark.regla
async def test_recientes_devuelve_ultimas_entradas_sin_detalle_y_soporta_vacio() -> None:
    repo_vacio = RepoAuditoriaFalso([])
    assert await _svc(repo_vacio).recientes(ADMIN, limite=5) == []
    assert repo_vacio.llamadas_recientes == [5]

    repo = RepoAuditoriaFalso([_fila(bita_id=50, tabla="predio", accion="INSERT", detalle={"x": 1})])
    entradas = await _svc(repo).recientes(ADMIN, limite=5)
    assert len(entradas) == 1
    assert entradas[0].categoria == "Predio"
    assert entradas[0].detalle is None
