"""Validación y agrupación del desglose de una lectura."""

from typing import Any


def agrupar_especies(valor: Any) -> dict[int, int]:
    """Agrupa conteos positivos; rechaza valores ambiguos y desbordamientos de integer."""
    if not isinstance(valor, list):
        raise ValueError("El desglose de especies debe ser una lista")
    resultado: dict[int, int] = {}
    for elemento in valor:
        if not isinstance(elemento, dict):
            raise ValueError("Cada especie debe contener identificador y conteo")
        especie, conteo = elemento.get("espm_id"), elemento.get("lect_conteo")
        if (
            type(especie) is not int
            or not 0 < especie <= 2147483647
            or type(conteo) is not int
            or conteo <= 0
        ):
            raise ValueError("Los identificadores y conteos deben ser enteros positivos")
        resultado[especie] = resultado.get(especie, 0) + conteo
    if sum(resultado.values()) > 2147483647:
        raise ValueError("El total de especímenes excede el máximo permitido")
    return resultado
