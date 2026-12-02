from datetime import datetime, timedelta
from uuid import UUID

from sigat_api.compartido.contratos import OperacionCampo
from sigat_api.compartido.tipos import AccionSync, Actor, EntidadSync, Linaje
from sigat_api.modules.registro.dominio import MotivoRechazo
from sigat_api.modules.registro.especies import agrupar_especies
from sigat_api.modules.registro.puertos import PuertoConfiguracion
from sigat_api.modules.registro.repositorio import RepositorioRegistro

_TOLERANCIA_RELOJ = timedelta(minutes=5)

_LINAJE_POR_ROL = {
    "TECNICO": Linaje.INSPECCION_OFICIAL,
    "AGRONOMO_SUPERVISOR": Linaje.INSPECCION_OFICIAL,
    "PRODUCTOR": Linaje.AUTORREPORTE,
    "ADMINISTRADOR": Linaje.AUTORREPORTE,
}


class ValidadorInvariantes:
    def __init__(self, configuracion: PuertoConfiguracion, repo: RepositorioRegistro) -> None:
        self._configuracion = configuracion
        self._repo = repo  # periodo_trampeo es de este módulo

    async def validar(
        self, op: OperacionCampo, ahora_servidor: datetime, actor: Actor
    ) -> MotivoRechazo | None:
        if op.entidad not in (EntidadSync.VISITA, EntidadSync.LECTURA_TRAMPA):
            return MotivoRechazo.VALOR_NO_VALIDO

        if op.t_observacion > ahora_servidor + _TOLERANCIA_RELOJ:
            return MotivoRechazo.FECHA_FUTURA
        if op.t_captura < op.t_observacion:
            return MotivoRechazo.VALOR_NO_VALIDO

        linaje = op.linaje or _LINAJE_POR_ROL.get(str(actor.rol))
        if linaje is None or linaje != _LINAJE_POR_ROL.get(str(actor.rol)):
            return MotivoRechazo.LINAJE_NO_PERMITIDO

        if op.entidad == EntidadSync.VISITA:
            return await self._validar_visita(op, actor)
        return await self._validar_lectura(op, actor)

    async def validar_alta_autorreporte(
        self, lote_id: int, t_observacion: datetime, ahora_servidor: datetime, actor: Actor
    ) -> MotivoRechazo | None:
        """Alta en línea de aplicación o cosecha. Sin tolerancia de reloj: la hora es la del servidor."""
        if _LINAJE_POR_ROL.get(str(actor.rol)) != Linaje.AUTORREPORTE:
            return MotivoRechazo.LINAJE_NO_PERMITIDO
        if t_observacion > ahora_servidor:
            return MotivoRechazo.FECHA_FUTURA
        if not await self._configuracion.lote_visible(actor.usua_id, lote_id):
            return MotivoRechazo.SIN_PERMISO_SOBRE_LOTE
        if not await self._configuracion.lote_activo_en(lote_id, t_observacion):
            return MotivoRechazo.LOTE_INACTIVO
        return None

    async def _validar_visita(self, op: OperacionCampo, actor: Actor) -> MotivoRechazo | None:
        try:
            pred_id = int(op.datos["pred_id"])
            lotes = [int(x) for x in op.datos["lote_ids"]]
            inicio = _instante(op.datos["visi_t_inicio_obs"])
            fin = _instante(op.datos["visi_t_fin_obs"])
        except (KeyError, TypeError, ValueError):
            return MotivoRechazo.VALOR_NO_VALIDO

        if not lotes:
            return MotivoRechazo.VALOR_NO_VALIDO
        if inicio > fin or fin > op.t_captura:
            return MotivoRechazo.VALOR_NO_VALIDO
        if op.version != 1:
            return MotivoRechazo.VERSION_INVALIDA

        for lote_id in lotes:
            if await self._configuracion.lote_predio(lote_id) != pred_id:
                return MotivoRechazo.SIN_PERMISO_SOBRE_LOTE
            if not await self._configuracion.lote_visible(actor.usua_id, lote_id):
                return MotivoRechazo.SIN_PERMISO_SOBRE_LOTE
            if not await self._configuracion.lote_activo_en(lote_id, op.t_observacion):
                return MotivoRechazo.LOTE_INACTIVO
        return None

    async def _validar_lectura(self, op: OperacionCampo, actor: Actor) -> MotivoRechazo | None:
        datos = op.datos
        try:
            visi_id = UUID(str(datos["visi_id"]))
            tram_id = int(datos["tram_id"])
            cond_id = int(datos["cond_id"])
            leida = datos["lect_leida"]
        except (KeyError, TypeError, ValueError):
            return MotivoRechazo.VALOR_NO_VALIDO
        if not isinstance(leida, bool) or cond_id not in (1, 2):
            return MotivoRechazo.VALOR_NO_VALIDO

        if not await self._repo.visita_existe(visi_id):
            return MotivoRechazo.REFERENCIA_PENDIENTE

        pertenencia = await self._configuracion.pertenencia_trampa(tram_id, op.t_observacion)
        if pertenencia is None or pertenencia.lote_id is None:
            # Sin lote vigente no hay dónde atribuir la lectura (ni periodo ni MTD): sí bloquea.
            return MotivoRechazo.TRAMPA_NO_PERTENECE_AL_LOTE
        if not pertenencia.lote_activo:
            return MotivoRechazo.LOTE_INACTIVO
        # RF-012: si la trampa pertenece a un lote distinto de los de la visita NO se bloquea;
        # el servidor lo deja marcado en lect_coincide_lote (ver servicio._aplicar_lectura).
        if not await self._configuracion.lote_visible(actor.usua_id, pertenencia.lote_id):
            return MotivoRechazo.SIN_PERMISO_SOBRE_LOTE

        periodo = await self._repo.periodo_de(pertenencia.lote_id, op.t_observacion.date())
        if periodo is None:
            return MotivoRechazo.FUERA_DE_PERIODO

        especies = None
        if "lect_especies" in datos:
            try:
                especies = agrupar_especies(datos["lect_especies"])
            except ValueError:
                return MotivoRechazo.VALOR_NO_VALIDO
            if especies and not await self._repo.especies_validas(list(especies)):
                return MotivoRechazo.VALOR_NO_VALIDO

        if leida:
            especimenes = datos.get("lect_especimenes")
            if especies:
                especimenes = sum(especies.values())
            if isinstance(especimenes, bool) or not isinstance(especimenes, int) or especimenes < 0:
                return MotivoRechazo.VALOR_NO_VALIDO
        else:
            if especies:
                return MotivoRechazo.VALOR_NO_VALIDO
            if datos.get("lect_especimenes") is not None:
                return MotivoRechazo.VALOR_NO_VALIDO
            justificacion = datos.get("lect_justificacion")
            if not isinstance(justificacion, str) or not justificacion.strip():
                return MotivoRechazo.VALOR_NO_VALIDO

        if op.accion == AccionSync.ANULAR:
            motivo = datos.get("lect_motivo_anulacion")
            if not isinstance(motivo, str) or not motivo.strip():
                return MotivoRechazo.VALOR_NO_VALIDO
        elif op.accion == AccionSync.CORREGIR and op.version > 1:
            motivo = datos.get("lect_motivo_correccion")
            if not isinstance(motivo, str) or not motivo.strip():
                return MotivoRechazo.VALOR_NO_VALIDO
        return None


def _instante(valor: object) -> datetime:
    if isinstance(valor, datetime):
        return valor
    return datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
