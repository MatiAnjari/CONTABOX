"""Pruebas de integración: cada verificación del flujo completo aparece como un caso de prueba."""
import pytest

_resultados = None


def _ejecutar_flujo():
    global _resultados
    if _resultados is None:
        from tests import flujo_completo  # ejecuta el flujo una sola vez
        _resultados = flujo_completo.RESULTADOS
    return _resultados


def pytest_generate_tests(metafunc):
    if "caso" in metafunc.fixturenames:
        resultados = _ejecutar_flujo()
        metafunc.parametrize("caso", resultados, ids=[f"{i + 1:03d} {m}" for i, (m, _ok) in enumerate(resultados)])


def test_flujo(caso):
    descripcion, aprobada = caso
    assert aprobada, descripcion
