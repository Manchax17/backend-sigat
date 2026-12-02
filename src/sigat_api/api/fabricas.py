"""RAÍZ DE COMPOSICIÓN por petición.

Único lugar donde se conectan los módulos entre sí: cada servicio recibe sus
repositorios (con la conexión de la petición) y los PUERTOS que necesita, que
aquí se satisfacen con servicios de otros módulos. Los módulos nunca se
importan entre ellos (import-linter lo verifica).
"""

from datetime import datetime
from functools import lru_cache

from fastapi import Depends

from sigat_api.api.dependencias import ConexionDep, ConexionPublicaDep, configuracion
from sigat_api.compartido.contratos import PertenenciaTrampa
from sigat_api.config import Configuracion
from sigat_api.infra.almacenamiento.objetos import AlmacenS3
from sigat_api.infra.cola.cola import ColaProcrastinate
from sigat_api.infra.reloj import RelojSistema
from sigat_api.infra.seguridad.tokens import ServicioTokens
from sigat_api.modules.auditoria.repositorio import RepositorioAuditoria
from sigat_api.modules.auditoria.servicio import ServicioAuditoria
from sigat_api.modules.catalogo.repositorio import RepositorioCatalogo
from sigat_api.modules.catalogo.servicio import ServicioCatalogo
from sigat_api.modules.concepto.repositorio import RepositorioConcepto
from sigat_api.modules.concepto.servicio import ServicioConcepto
from sigat_api.modules.configuracion.repositorio import RepositorioConfiguracion
from sigat_api.modules.configuracion.servicio import (
    ServicioLotes,
    ServicioPaqueteCampo,
    ServicioPredios,
    ServicioPrograma,
    ServicioReticula,
    ServicioTrampas,
)
from sigat_api.modules.identidad.repositorio import RepositorioIdentidad
from sigat_api.modules.identidad.servicio import (
    ServicioAutenticacion,
    ServicioAutorizacion,
    ServicioPerfil,
    ServicioUsuarios,
)
from sigat_api.modules.imagenes.repositorio import RepositorioArchivos
from sigat_api.modules.imagenes.servicio import ServicioArchivos
from sigat_api.modules.notificaciones.repositorio import RepositorioNotificaciones
from sigat_api.modules.notificaciones.servicio import ServicioNotificaciones
from sigat_api.modules.planificacion.repositorio import RepositorioPlanificacion
from sigat_api.modules.planificacion.servicio import ServicioPlanificacion
from sigat_api.modules.registro.mtd import MotorMtd
from sigat_api.modules.registro.repositorio import RepositorioRegistro
from sigat_api.modules.registro.servicio import ServicioConsultaRegistro, ServicioRegistro, ServicioRevision
from sigat_api.modules.registro.validador import ValidadorInvariantes
from sigat_api.modules.sincronizacion.repositorio import RepositorioSincronizacion
from sigat_api.modules.sincronizacion.servicio import (
    RegistradorOperacionesEnLinea,
    ServicioDispositivos,
    ServicioSincronizacion,
)


# ---------------------------------------------------------------- recursos de proceso (singleton)
@lru_cache
def _cola() -> ColaProcrastinate:
    return ColaProcrastinate()


@lru_cache
def _reloj() -> RelojSistema:
    return RelojSistema()


def _almacen(cfg: Configuracion = Depends(configuracion)) -> AlmacenS3:
    return AlmacenS3(cfg)


# ---------------------------------------------------------------- identidad
def servicio_autenticacion(
    con: ConexionPublicaDep, cfg: Configuracion = Depends(configuracion)
) -> ServicioAutenticacion:
    return ServicioAutenticacion(
        RepositorioIdentidad(con),
        ServicioDispositivos(RepositorioSincronizacion(con)),
        ServicioTokens(cfg),
        cfg,
        avisos=ServicioNotificaciones(RepositorioNotificaciones(con)),
    )


def servicio_autenticacion_actor(
    con: ConexionDep, cfg: Configuracion = Depends(configuracion)
) -> ServicioAutenticacion:
    return ServicioAutenticacion(
        RepositorioIdentidad(con),
        ServicioDispositivos(RepositorioSincronizacion(con)),
        ServicioTokens(cfg),
        cfg,
    )


def servicio_archivos(con: ConexionDep, almacen: AlmacenS3 = Depends(_almacen)) -> ServicioArchivos:
    return ServicioArchivos(RepositorioArchivos(con), almacen, _cola())


def servicio_perfil(
    con: ConexionDep, archivos: ServicioArchivos = Depends(servicio_archivos)
) -> ServicioPerfil:
    return ServicioPerfil(RepositorioIdentidad(con), archivos)


def servicio_usuarios(con: ConexionDep) -> ServicioUsuarios:
    return ServicioUsuarios(RepositorioIdentidad(con))


def servicio_autorizacion(con: ConexionDep) -> ServicioAutorizacion:
    return ServicioAutorizacion(RepositorioIdentidad(con))


# ---------------------------------------------------------------- catálogo y configuración
def servicio_catalogo(con: ConexionDep) -> ServicioCatalogo:
    return ServicioCatalogo(RepositorioCatalogo(con), _cola())


def servicio_predios(con: ConexionDep) -> ServicioPredios:
    return ServicioPredios(RepositorioConfiguracion(con), _cola())


def servicio_lotes(con: ConexionDep) -> ServicioLotes:
    return ServicioLotes(RepositorioConfiguracion(con), _cola())


def servicio_trampas(con: ConexionDep) -> ServicioTrampas:
    return ServicioTrampas(RepositorioConfiguracion(con), _cola())


def servicio_programa(con: ConexionDep) -> ServicioPrograma:
    return ServicioPrograma(RepositorioConfiguracion(con), _cola())


def servicio_reticula(con: ConexionDep) -> ServicioReticula:
    return ServicioReticula(RepositorioConfiguracion(con), _cola())


def servicio_paquete(con: ConexionDep) -> ServicioPaqueteCampo:
    return ServicioPaqueteCampo(RepositorioConfiguracion(con))


# ---------------------------------------------------------------- registro, sincronización, planificación
class _AdaptadorConfiguracionParaRegistro:
    def __init__(self, repo: RepositorioConfiguracion) -> None:
        self._repo = repo

    async def pertenencia_trampa(self, tram_id: int, instante: datetime) -> PertenenciaTrampa | None:
        fila = await self._repo.pertenencia_trampa(tram_id, instante)
        if fila is None:
            return None
        return PertenenciaTrampa(
            tram_id=tram_id,
            ubic_id=int(fila["ubic_id"]),
            lote_id=int(fila["lote_id"]) if fila.get("lote_id") is not None else None,
            pred_id=int(fila["pred_id"]),
            lote_activo=await self._repo.lote_activo_en(int(fila["lote_id"]), instante)
            if fila.get("lote_id") is not None
            else False,
        )

    async def lote_activo_en(self, lote_id: int, instante: datetime) -> bool:
        return await self._repo.lote_activo_en(lote_id, instante)

    async def lote_visible(self, usua_id: int, lote_id: int) -> bool:
        return await self._repo.lote_visible(usua_id, lote_id)

    async def lote_predio(self, lote_id: int) -> int | None:
        return await self._repo.lote_predio(lote_id)


def servicio_planificacion(con: ConexionDep) -> ServicioPlanificacion:
    return ServicioPlanificacion(RepositorioPlanificacion(con))


class _ReprocesoLectura:
    def __init__(self, con: ConexionDep) -> None:
        self._con = con

    async def reprocesar_lectura(self, lote_id: int, observado_en: datetime, oper_id: int) -> None:
        from sqlalchemy import text

        periodos = (
            (
                await self._con.execute(
                    text("""
SELECT p.peri_id, (:observado AT TIME ZONE pr.pred_zona_horaria)::date AS fecha_efecto
FROM sigat.periodo_trampeo p
JOIN sigat.lote l ON l.lote_id = p.lote_id
JOIN sigat.predio pr ON pr.pred_id = l.pred_id
WHERE p.lote_id = :lote AND p.peri_fin >= (:observado AT TIME ZONE pr.pred_zona_horaria)::date
ORDER BY p.peri_inicio, p.peri_id
"""),
                    {"lote": lote_id, "observado": observado_en},
                )
            )
            .mappings()
            .all()
        )
        motor = MotorMtd(self._con)
        concepto = ServicioConcepto(RepositorioConcepto(self._con))
        for periodo in periodos:
            peri_id = int(periodo["peri_id"])
            indice = await motor.recalcular_periodo(peri_id, f"Cambio en lectura, operación {oper_id}")
            if indice is not None:
                await concepto.reemitir(
                    peri_id,
                    indice,
                    f"Cambio en lectura, operación {oper_id}",
                    fecha_observada=periodo["fecha_efecto"],
                )


def servicio_registro(con: ConexionDep) -> ServicioRegistro:
    repo = RepositorioRegistro(con)
    configuracion_registro = _AdaptadorConfiguracionParaRegistro(RepositorioConfiguracion(con))
    validador = ValidadorInvariantes(configuracion_registro, repo)
    operaciones = RegistradorOperacionesEnLinea(RepositorioSincronizacion(con))
    return ServicioRegistro(
        repo,
        validador,
        operaciones=operaciones,
        configuracion=configuracion_registro,
        reloj=_reloj(),
        reproceso=_ReprocesoLectura(con),
    )


def servicio_sincronizacion(
    con: ConexionDep,
    registro: ServicioRegistro = Depends(servicio_registro),
    planificacion: ServicioPlanificacion = Depends(servicio_planificacion),
    cfg: Configuracion = Depends(configuracion),
) -> ServicioSincronizacion:
    return ServicioSincronizacion(
        RepositorioSincronizacion(con),
        registro=registro,
        planificacion=planificacion,
        reloj=_reloj(),
        cfg=cfg,
    )


def servicio_revision(con: ConexionDep, cfg: Configuracion = Depends(configuracion)) -> ServicioRevision:
    return ServicioRevision(RepositorioRegistro(con), _reloj(), cfg.sync_umbral_deriva_reloj_seg)


def servicio_consulta_registro(con: ConexionDep) -> ServicioConsultaRegistro:
    return ServicioConsultaRegistro(RepositorioRegistro(con))


# ---------------------------------------------------------------- concepto, notificaciones, auditoría
def servicio_concepto(con: ConexionDep, cfg: Configuracion = Depends(configuracion)) -> ServicioConcepto:
    return ServicioConcepto(RepositorioConcepto(con), cfg.zona_horaria_predeterminada)


def servicio_notificaciones(con: ConexionDep) -> ServicioNotificaciones:
    return ServicioNotificaciones(RepositorioNotificaciones(con))


def servicio_auditoria(con: ConexionDep) -> ServicioAuditoria:
    return ServicioAuditoria(RepositorioAuditoria(con))
