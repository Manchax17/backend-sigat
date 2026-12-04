"""Casos de uso de auditoría."""

import base64
import binascii
import json
from datetime import datetime
from typing import Any

from sigat_api.compartido.errores import ErrorDominio
from sigat_api.compartido.esquemas import Pagina
from sigat_api.compartido.tipos import Actor
from sigat_api.modules.auditoria import esquemas as e
from sigat_api.modules.auditoria.repositorio import RepositorioAuditoria

TAMANO_PAGINA = 50

# bita_tabla -> categoría que muestra la web
CATEGORIAS: dict[str, e.CategoriaAuditoria] = {
    "usuario": "Usuarios",
    "persona": "Usuarios",
    "usuario_predio": "Usuarios",
    "predio": "Predio",
    "lote": "Predio",
    "lote_geometria": "Predio",
    "reticula": "Predio",
    "trampa": "Trampas",
    "ubicacion_trampa": "Trampas",
    "programa_inspeccion": "Configuración",
    "paquete_campo": "Configuración",
    "lectura_trampa": "Registros",
    "visita": "Registros",
    "aplicacion_fitosanitaria": "Registros",
    "cosecha": "Registros",
    "planificacion": "Registros",
    "concepto_aptitud": "Registros",
}

_TABLAS_PERSONALES = frozenset({"usuario", "persona"})
_CLAVES_SENSIBLES = ("contrasena", "password", "clave", "hash", "salt", "token", "secreto", "pin")
_ACCION_TEXTO: dict[str, str] = {
    "INSERT": "Creación",
    "UPDATE": "Actualización",
    "DELETE": "Eliminación",
    "ACCESO": "Consulta",
    "SYNC": "Sincronización",
}


class CursorInvalido(ErrorDominio):
    estado_http = 400
    codigo = "CURSOR_INVALIDO"
    titulo = "El cursor de paginación no es válido"


class ServicioAuditoria:
    def __init__(self, repo: RepositorioAuditoria) -> None:
        self._repo = repo

    async def listar(
        self,
        actor: Actor,
        desde: datetime | None,
        hasta: datetime | None,
        categoria: e.CategoriaAuditoria | None,
        usua_id: int | None,
        con_detalle: bool,
        cursor: str | None,
    ) -> Pagina[e.EntradaAuditoria]:
        """Solo ADMINISTRADOR. Ver el detalle de una fila con datos personales registra ACCESO."""
        tablas, excluir_tablas = _filtro_tablas(categoria)
        clave = _decodificar_cursor(cursor)
        filas = await self._repo.listar(
            desde, hasta, tablas, usua_id, clave, TAMANO_PAGINA + 1, excluir_tablas=excluir_tablas
        )

        visibles = filas[:TAMANO_PAGINA]
        items = [_a_entrada(f, con_detalle=con_detalle) for f in visibles]

        if con_detalle:
            for f in visibles:
                if f["bita_tabla"] in _TABLAS_PERSONALES and f["bita_accion"] != "ACCESO":
                    await self._repo.registrar_acceso(
                        actor.usua_id,
                        str(f["bita_tabla"]),
                        str(f["bita_registro"]),
                        {"bita_id": f["bita_id"], "consulta": "auditoria.detalle"},
                    )

        siguiente: str | None = None
        if len(filas) > TAMANO_PAGINA and items:
            ultima = items[-1]
            siguiente = _codificar_cursor(ultima.bita_t_registro, ultima.bita_id)
        return Pagina[e.EntradaAuditoria](items=items, siguiente=siguiente)

    async def recientes(self, actor: Actor, limite: int = 5) -> list[e.EntradaAuditoria]:
        """Últimas entradas de bitácora sin detalle (para el panel del administrador)."""
        _ = actor
        filas = await self._repo.recientes(max(1, min(limite, TAMANO_PAGINA)))
        return [_a_entrada(f, con_detalle=False) for f in filas]


def _filtro_tablas(categoria: e.CategoriaAuditoria | None) -> tuple[list[str] | None, list[str] | None]:
    if categoria is None:
        return None, None
    if categoria == "Sistema":
        return None, list(CATEGORIAS.keys())
    return [tabla for tabla, cat in CATEGORIAS.items() if cat == categoria], None


def _sanitizar_detalle(valor: Any) -> Any:
    if isinstance(valor, dict):
        return {
            k: _sanitizar_detalle(v)
            for k, v in valor.items()
            if not any(s in str(k).lower() for s in _CLAVES_SENSIBLES)
        }
    if isinstance(valor, list):
        return [_sanitizar_detalle(v) for v in valor]
    return valor


def _a_entrada(fila: dict[str, Any], *, con_detalle: bool) -> e.EntradaAuditoria:
    tabla = str(fila["bita_tabla"])
    registro = str(fila["bita_registro"])
    accion = str(fila["bita_accion"])
    categoria: e.CategoriaAuditoria = CATEGORIAS.get(tabla, "Sistema")
    accion_legible = _ACCION_TEXTO.get(accion, accion)
    detalle = (
        _sanitizar_detalle(fila.get("bita_detalle")) if con_detalle and fila.get("bita_detalle") else None
    )
    return e.EntradaAuditoria(
        bita_id=int(fila["bita_id"]),
        bita_t_registro=fila["bita_t_registro"],
        usua_id=fila.get("usua_id"),
        usuario=fila.get("usuario"),
        bita_tabla=tabla,
        bita_registro=registro,
        bita_accion=fila["bita_accion"],
        categoria=categoria,
        resumen=f"{accion_legible} en {tabla} · #{registro}",
        detalle=detalle,
    )


def _codificar_cursor(t_registro: datetime, bita_id: int) -> str:
    return (
        base64.urlsafe_b64encode(json.dumps([t_registro.isoformat(), bita_id]).encode()).decode().rstrip("=")
    )


def _decodificar_cursor(cursor: str | None) -> tuple[datetime, int] | None:
    if not cursor:
        return None
    try:
        relleno = "=" * (-len(cursor) % 4)
        crudo = json.loads(base64.urlsafe_b64decode(cursor + relleno))
        if (
            not isinstance(crudo, list)
            or len(crudo) != 2
            or not isinstance(crudo[0], str)
            or not isinstance(crudo[1], int)
            or isinstance(crudo[1], bool)
            or not (1 <= crudo[1] <= (2**63 - 1))
        ):
            raise ValueError("formato")
        instante = datetime.fromisoformat(crudo[0])
        if instante.tzinfo is None:
            raise ValueError("zona horaria")
        return instante, crudo[1]
    except (binascii.Error, ValueError, TypeError, UnicodeDecodeError) as exc:
        raise CursorInvalido("Pida de nuevo la primera página sin cursor.") from exc
