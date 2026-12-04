"""Consulta de bitácora."""

import json
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


class RepositorioAuditoria:
    def __init__(self, con: AsyncConnection) -> None:
        self._con = con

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
        """Entradas más recientes primero, paginadas por ``(bita_t_registro, bita_id)``."""
        filas = await self._con.execute(
            text(
                """
SELECT b.bita_id, b.bita_t_registro, b.usua_id, u.usua_usuario AS usuario,
       b.bita_tabla, b.bita_registro, b.bita_accion, b.bita_detalle
  FROM sigat.bitacora_auditoria b
  LEFT JOIN sigat.usuario u ON u.usua_id = b.usua_id
 WHERE (CAST(:desde AS timestamptz) IS NULL OR b.bita_t_registro >= CAST(:desde AS timestamptz))
   AND (CAST(:hasta AS timestamptz) IS NULL OR b.bita_t_registro <= CAST(:hasta AS timestamptz))
   AND (CAST(:tablas AS text[]) IS NULL OR b.bita_tabla = ANY(CAST(:tablas AS text[])))
   AND (CAST(:excluir_tablas AS text[]) IS NULL
        OR NOT (b.bita_tabla = ANY(CAST(:excluir_tablas AS text[]))))
   AND (CAST(:usua_id AS integer) IS NULL OR b.usua_id = CAST(:usua_id AS integer))
   AND (CAST(:cursor_t AS timestamptz) IS NULL
        OR (b.bita_t_registro, b.bita_id) < (CAST(:cursor_t AS timestamptz), CAST(:cursor_id AS bigint)))
 ORDER BY b.bita_t_registro DESC, b.bita_id DESC
 LIMIT :limite
"""
            ),
            {
                "desde": desde,
                "hasta": hasta,
                "tablas": tablas,
                "excluir_tablas": excluir_tablas,
                "usua_id": usua_id,
                "cursor_t": despues_de[0] if despues_de else None,
                "cursor_id": despues_de[1] if despues_de else None,
                "limite": limite,
            },
        )
        return [dict(f) for f in filas.mappings()]

    async def recientes(self, limite: int) -> list[dict[str, Any]]:
        """Últimas entradas del sistema para el panel del administrador (sin ``bita_detalle``)."""
        filas = await self._con.execute(
            text(
                """
SELECT b.bita_id, b.bita_t_registro, b.usua_id, u.usua_usuario AS usuario,
       b.bita_tabla, b.bita_registro, b.bita_accion, NULL::jsonb AS bita_detalle
  FROM sigat.bitacora_auditoria b
  LEFT JOIN sigat.usuario u ON u.usua_id = b.usua_id
 ORDER BY b.bita_t_registro DESC, b.bita_id DESC
 LIMIT :limite
"""
            ),
            {"limite": limite},
        )
        return [dict(f) for f in filas.mappings()]

    async def registrar_acceso(
        self, usua_id: int, tabla: str, registro: str, detalle: dict[str, Any]
    ) -> None:
        """Registra en bitácora la consulta con detalle de filas con datos personales."""
        await self._con.execute(
            text(
                """
INSERT INTO sigat.bitacora_auditoria (bita_tabla, bita_registro, bita_accion, usua_id, bita_detalle)
VALUES (:tabla, :registro, 'ACCESO', :usua_id, CAST(:detalle AS jsonb))
"""
            ),
            {
                "tabla": tabla,
                "registro": registro,
                "usua_id": usua_id,
                "detalle": json.dumps(detalle, default=str),
            },
        )
