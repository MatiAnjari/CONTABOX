"""Pruebas unitarias de la lógica de negocio pura (sin base de datos)."""
from datetime import date
from decimal import Decimal

import pytest

from app.errors import ErrorNegocio
from app.security import hash_password, password_temporal, validar_password, verificar_password
from app.services.inventario import entero_positivo, monto, normalizar_sku
from app.services.kpis import _pct
from app.services.recuperacion import _normalizar
from app.services.ventas import calcular_totales, sumar_meses
from app.utils.rut import calcular_dv, formatear_rut, normalizar_rut


# --- Seguridad: contraseñas (ISO 27001 / OWASP A02)
def test_hash_bcrypt_costo_12_y_salt_aleatorio():
    h1, h2 = hash_password("clave1234"), hash_password("clave1234")
    assert h1.startswith("$2b$12$") and h1 != h2


def test_verificar_password_correcta_e_incorrecta():
    h = hash_password("clave1234")
    assert verificar_password("clave1234", h)
    assert not verificar_password("otra1234", h)


def test_verificar_password_hash_danado_no_cae():
    assert verificar_password("x", "no-es-un-hash") is False


def test_password_temporal_largo_y_unica():
    claves = {password_temporal() for _ in range(50)}
    assert len(claves) == 50 and all(len(c) == 10 for c in claves)


@pytest.mark.parametrize("clave,errores", [("abc", 2), ("solotexto", 1), ("12345678", 1), ("clave1234", 0)])
def test_validar_password_politica(clave, errores):
    assert len(validar_password(clave, clave)) == errores


def test_validar_password_confirmacion_distinta():
    assert validar_password("clave1234", "clave9999")


# --- RUT chileno (módulo 11)
@pytest.mark.parametrize("cuerpo,dv", [("12345678", "5"), ("11111111", "1"), ("76123456", "0"), ("10000013", "K")])
def test_calcular_dv(cuerpo, dv):
    assert calcular_dv(cuerpo) == dv


@pytest.mark.parametrize("entrada,esperado", [
    ("12.345.678-5", "12345678-5"), ("12345678-5", "12345678-5"), ("123456785", "12345678-5"),
    ("12.345.678-9", None), ("abc", None), ("", None),
])
def test_normalizar_rut(entrada, esperado):
    assert normalizar_rut(entrada) == esperado


def test_formatear_rut():
    assert formatear_rut("12345678-5") == "12.345.678-5"


# --- Ventas: IVA incluido y garantía
def test_calcular_totales_iva_19():
    t = calcular_totales(Decimal("11900"), Decimal("0"))
    assert t["neto"] == Decimal("10000") and t["iva"] == Decimal("1900") and t["total"] == Decimal("11900")


def test_calcular_totales_con_descuento_cuadra():
    t = calcular_totales(Decimal("10990"), Decimal("990"))
    assert t["total"] == Decimal("10000") and t["neto"] + t["iva"] == t["total"]


@pytest.mark.parametrize("inicio,meses,fin", [
    (date(2026, 1, 31), 1, date(2026, 2, 28)), (date(2028, 1, 31), 1, date(2028, 2, 29)),
    (date(2026, 11, 15), 3, date(2027, 2, 15)), (date(2026, 5, 10), 12, date(2027, 5, 10)),
])
def test_sumar_meses_garantia(inicio, meses, fin):
    assert sumar_meses(inicio, meses) == fin


# --- Inventario: validaciones de entrada
@pytest.mark.parametrize("texto,valor", [("1.990", Decimal("1990.00")), ("1990,5", Decimal("1990.50")), ("$ 2.500", Decimal("2500.00"))])
def test_monto_formato_chileno(texto, valor):
    assert monto(texto, "Monto") == valor


@pytest.mark.parametrize("texto", ["-5", "abc", "0"])
def test_monto_invalido(texto):
    with pytest.raises(ErrorNegocio):
        monto(texto, "Monto")


@pytest.mark.parametrize("valor", ["0", "-3", "2.5", "x", "2000000"])
def test_entero_positivo_rechaza(valor):
    with pytest.raises(ErrorNegocio):
        entero_positivo(valor, "Cantidad")


def test_normalizar_sku():
    assert normalizar_sku("  abc-123 ") == "ABC-123"
    with pytest.raises(ErrorNegocio):
        normalizar_sku("")
    with pytest.raises(ErrorNegocio):
        normalizar_sku("X" * 51)


# --- KPIs
def test_pct_y_division_por_cero():
    assert _pct(95, 100) == 95.0 and _pct(1, 3) == 33.3 and _pct(5, 0) is None


# --- Recuperación de contraseña: respuestas normalizadas
def test_normalizar_respuesta_seguridad():
    assert _normalizar("  Valparaíso!! ") == _normalizar("valparaiso") == "valparaiso"
