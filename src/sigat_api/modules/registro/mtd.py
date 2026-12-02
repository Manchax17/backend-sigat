"""MOTOR DE UMBRALES MTD (Arquitectura §5.4, ADR-13, RN-001).

El MTD con AUTORIDAD se calcula SOLO aquí. El dispositivo muestra una
estimación marcada como tal (ADR-15) y nunca la envía como dato.

    MTD = M / (T × D)        [moscas / trampa / día]
    M = moscas capturadas en las trampas atendidas del periodo (lecturas vigentes,
        linaje inspeccion_oficial, no anuladas, lect_leida = true)
    T = trampas atendidas
    D = promedio de días de exposición
    T × D = 0  -> indi_valor NULL

Contraste (RF-024) con el umbral de ``programa_inspeccion`` VIGENTE EN LA FECHA DEL
PERIODO (no el de hoy). Sin umbral -> ``sin_umbral`` y el concepto queda ``no_emitido``
(UQQ-004: el umbral oficial no existe todavía; NO se inventa).
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from sigat_api.compartido.tipos import ResultadoContraste


@dataclass(frozen=True, slots=True)
class EntradaMtd:
    moscas: int
    trampas: int
    dias_exposicion: Decimal
    umbral: Decimal | None


@dataclass(frozen=True, slots=True)
class SalidaMtd:
    valor: Decimal | None
    contraste: ResultadoContraste | None


@dataclass(frozen=True, slots=True)
class ExposicionLectura:
    tram_id: int
    observada_en: datetime
    lectura_anterior: datetime | None = None


def exposicion_periodo(inicio: datetime, lecturas: list[ExposicionLectura]) -> tuple[int, Decimal]:
    """Cuenta trampas distintas y promedia los intervalos entre lecturas efectivas.

    ``inicio`` es medianoche del primer día del periodo en la zona del predio. Las
    lecturas recibidas aquí deben ser vigentes, oficiales y efectivamente leídas.
    """
    anteriores: dict[int, datetime] = {}
    intervalos: list[Decimal] = []
    for lectura in sorted(lecturas, key=lambda item: (item.observada_en, item.tram_id)):
        previo = anteriores.get(lectura.tram_id, lectura.lectura_anterior or inicio)
        delta = lectura.observada_en - previo
        microsegundos = ((delta.days * 86400 + delta.seconds) * 1000000) + delta.microseconds
        if microsegundos < 0:
            raise ValueError("La lectura no puede ser anterior al inicio del periodo")
        intervalos.append(Decimal(microsegundos) / Decimal(86400000000))
        anteriores[lectura.tram_id] = lectura.observada_en
    if not intervalos:
        return 0, Decimal("0.000")
    promedio = (sum(intervalos, Decimal(0)) / Decimal(len(intervalos))).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP
    )
    return len(anteriores), promedio


def calcular(entrada: EntradaMtd) -> SalidaMtd:
    """Calcula el valor con la precisión de la columna generada en PostgreSQL.

    Sin denominador no hay valor ni contraste, aunque exista un umbral.
    """
    denominador = entrada.trampas * entrada.dias_exposicion
    if denominador == 0:
        return SalidaMtd(valor=None, contraste=None)
    valor = (Decimal(entrada.moscas) / denominador).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    if entrada.umbral is None:
        contraste = ResultadoContraste.SIN_UMBRAL
    elif valor >= entrada.umbral:
        contraste = ResultadoContraste.IGUAL_O_SUPERIOR_UMBRAL
    else:
        contraste = ResultadoContraste.POR_DEBAJO_UMBRAL
    return SalidaMtd(valor=valor, contraste=contraste)


class MotorMtd:
    """Orquesta el recálculo de un periodo: lee lecturas vigentes, inserta ``indice_mtd``
    versión n+1 con ``indi_motivo_recalculo`` y ``indice_mtd_lectura``. Append-only."""

    def __init__(self, con: AsyncConnection) -> None:
        self._con = con

    async def recalcular_periodo(self, peri_id: int, motivo: str) -> int | None:
        """Recalcula índices vigentes en la transacción del llamador.

        El periodo se bloquea para serializar versiones concurrentes. Sin exposición
        válida no se inserta índice ni se emite concepto.
        """
        periodo = (
            (
                await self._con.execute(
                    text("""
SELECT p.peri_inicio, p.peri_fin, p.lote_id, g.prog_umbral_exportacion_mtd AS umbral,
       g.norm_id, pr.pred_zona_horaria AS zona
  FROM sigat.periodo_trampeo p
  JOIN sigat.programa_inspeccion g ON g.prog_id = p.prog_id
  JOIN sigat.lote l ON l.lote_id = p.lote_id
  JOIN sigat.predio pr ON pr.pred_id = l.pred_id
 WHERE p.peri_id = :peri FOR UPDATE OF p
"""),
                    {"peri": peri_id},
                )
            )
            .mappings()
            .first()
        )
        if periodo is None:
            raise ValueError("El periodo no existe")
        filas = (
            (
                await self._con.execute(
                    text("""
SELECT l.lect_id, l.tram_id, l.lect_t_observacion, l.lect_especimenes,
       (SELECT max(prev.lect_t_observacion) FROM sigat.v_lectura_vigente prev
         WHERE prev.tram_id = l.tram_id AND prev.lect_leida
           AND prev.lect_linaje = 'inspeccion_oficial'
           AND prev.lect_t_observacion < l.lect_t_observacion) AS lectura_anterior,
       COALESCE(jsonb_object_agg(e.lect_espm_id, e.lect_conteo)
                FILTER (WHERE e.lect_espm_id IS NOT NULL), '{}'::jsonb) AS especies
  FROM sigat.v_lectura_vigente l
  JOIN sigat.ubicacion_trampa u ON u.ubic_id = l.ubic_id
  LEFT JOIN sigat.lectura_trampa_especie e ON e.lect_id = l.lect_id
 WHERE u.lote_id = :lote AND l.lect_leida AND l.lect_linaje = 'inspeccion_oficial'
   AND (l.lect_t_observacion AT TIME ZONE :zona)::date BETWEEN :inicio AND :fin
 GROUP BY l.lect_id, l.tram_id, l.lect_t_observacion, l.lect_especimenes
 ORDER BY l.lect_t_observacion, l.lect_id
"""),
                    {
                        "lote": periodo["lote_id"],
                        "zona": periodo["zona"],
                        "inicio": periodo["peri_inicio"],
                        "fin": periodo["peri_fin"],
                    },
                )
            )
            .mappings()
            .all()
        )
        zona = ZoneInfo(periodo["zona"])
        inicio = datetime.combine(periodo["peri_inicio"], datetime.min.time(), tzinfo=zona)
        trampas, dias = exposicion_periodo(
            inicio,
            [
                ExposicionLectura(
                    f["tram_id"],
                    f["lect_t_observacion"].astimezone(zona),
                    f["lectura_anterior"].astimezone(zona) if f["lectura_anterior"] else None,
                )
                for f in filas
            ],
        )
        disponible = bool(trampas and dias)
        await self._con.execute(
            text("""
INSERT INTO sigat.periodo_mtd_estado (peri_id, peri_disponible)
VALUES (:peri, :disponible)
ON CONFLICT (peri_id) DO UPDATE SET peri_disponible = EXCLUDED.peri_disponible,
                                    peri_actualizado_en = now()
"""),
            {"peri": peri_id, "disponible": disponible},
        )
        if not trampas or not dias:
            return None
        catalogo = (
            (await self._con.execute(text("SELECT espm_id, espm_codigo, espm_tipo FROM sigat.especie_mosca")))
            .mappings()
            .all()
        )
        por_id = {int(f["espm_id"]): f for f in catalogo}
        ceratitis = next((i for i, f in por_id.items() if f["espm_codigo"] == 1), None)
        if ceratitis is None:
            raise ValueError("No existe Ceratitis capitata en el catálogo")
        import json

        totales: dict[int | None, int] = {None: 0}
        for fila in filas:
            desglose: Any = fila["especies"]
            if isinstance(desglose, str):
                desglose = json.loads(desglose)
            if not desglose:
                totales[None] += int(fila["lect_especimenes"])
            for clave, cantidad in desglose.items():
                especie_capturada = int(clave)
                if especie_capturada == ceratitis:
                    totales[None] += int(cantidad)
                if especie_capturada in por_id and por_id[especie_capturada]["espm_tipo"] == "especie":
                    totales[especie_capturada] = totales.get(especie_capturada, 0) + int(cantidad)
        anteriores = (
            (
                await self._con.execute(
                    text(
                        "SELECT espm_id FROM sigat.v_mtd_vigente WHERE peri_id = :peri AND espm_id IS NOT NULL"
                    ),
                    {"peri": peri_id},
                )
            )
            .scalars()
            .all()
        )
        for especie_anterior in anteriores:
            totales.setdefault(int(especie_anterior), 0)
        ids = {f["lect_id"] for f in filas}
        global_id: int | None = None
        for especie, moscas in totales.items():
            salida = calcular(EntradaMtd(moscas, trampas, dias, periodo["umbral"]))
            anterior = (
                (
                    await self._con.execute(
                        text("""
SELECT * FROM sigat.v_mtd_vigente
 WHERE peri_id = :peri AND espm_id IS NOT DISTINCT FROM :especie
"""),
                        {"peri": peri_id, "especie": especie},
                    )
                )
                .mappings()
                .first()
            )
            anterior_ids = set()
            if anterior is not None:
                anterior_ids = set(
                    (
                        await self._con.execute(
                            text("SELECT lect_id FROM sigat.indice_mtd_lectura WHERE indi_id = :indi"),
                            {"indi": anterior["indi_id"]},
                        )
                    ).scalars()
                )
            igual = (
                anterior is not None
                and anterior_ids == ids
                and (
                    anterior["indi_moscas"],
                    anterior["indi_trampas"],
                    anterior["indi_dias_exposicion"],
                    anterior["indi_umbral_aplicado"],
                    anterior["norm_id"],
                )
                == (moscas, trampas, dias, periodo["umbral"], periodo["norm_id"])
            )
            if igual and anterior is not None:
                indi_id = int(anterior["indi_id"])
            else:
                indi_id = int(
                    await self._con.scalar(
                        text("""
INSERT INTO sigat.indice_mtd (peri_id, espm_id, indi_version, indi_moscas, indi_trampas,
 indi_dias_exposicion, indi_umbral_aplicado, norm_id, indi_resultado_contraste, indi_motivo_recalculo)
VALUES (:peri, :especie, :version, :moscas, :trampas, :dias, :umbral, :norma, :contraste, :motivo)
RETURNING indi_id
"""),
                        {
                            "peri": peri_id,
                            "especie": especie,
                            "version": int(anterior["indi_version"]) + 1 if anterior else 1,
                            "moscas": moscas,
                            "trampas": trampas,
                            "dias": dias,
                            "umbral": periodo["umbral"],
                            "norma": periodo["norm_id"],
                            "contraste": salida.contraste.value if salida.contraste else None,
                            "motivo": motivo,
                        },
                    )
                )
                for lect_id in ids:
                    await self._con.execute(
                        text("INSERT INTO sigat.indice_mtd_lectura (indi_id, lect_id) VALUES (:indi, :lect)"),
                        {"indi": indi_id, "lect": lect_id},
                    )
            if especie is None:
                global_id = indi_id
        return global_id
