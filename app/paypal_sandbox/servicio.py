"""PayPal simulado: un "sandbox" local que imita la Orders API v2 de PayPal.

No se conecta a PayPal ni mueve dinero real. Sirve para demostrar el flujo completo de
un pago en línea dentro del Punto de Venta:

    1. crear_orden()   -> estado CREATED   (ContaBox pide cobrar el total de la venta)
    2. aprobar()       -> estado APPROVED  (el cliente inicia sesión en la página simulada y paga)
    3. capturar()      -> estado COMPLETED (ContaBox confirma la venta y captura el pago
                                            en la MISMA transacción SQL que descuenta el stock)
    cancelar()         -> estado VOIDED    (el cliente o el vendedor desisten)

Las órdenes se guardan en la tabla paypal_ordenes. Los identificadores tienen el mismo
formato que los de PayPal (17 caracteres alfanuméricos en mayúscula).
"""
from __future__ import annotations

import secrets
import string
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from flask import current_app

from .. import db
from ..errors import ErrorNegocio

ALFABETO = string.ascii_uppercase + string.digits

# Cuentas de comprador del sandbox: correo -> (contraseña, resultado al pagar).
CUENTAS_SANDBOX: dict[str, tuple[str, str]] = {
    "comprador@sandbox.contabox.cl": ("sandbox123", "APROBAR"),
    "cliente.demo@sandbox.contabox.cl": ("sandbox123", "APROBAR"),
    "sin.fondos@sandbox.contabox.cl": ("sandbox123", "RECHAZAR"),
}


def _id(largo: int = 17) -> str:
    return "".join(secrets.choice(ALFABETO) for _ in range(largo))


def tasa() -> Decimal:
    return Decimal(str(current_app.config["PAYPAL_TASA_CLP_USD"]))


def a_dolares(monto_clp: Decimal) -> Decimal:
    """Convierte pesos a dólares con 2 decimales (mínimo USD 0,01)."""
    usd = (Decimal(monto_clp) / tasa()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return max(usd, Decimal("0.01"))


def _vigente(orden: dict[str, Any]) -> bool:
    minutos = current_app.config["PAYPAL_MINUTOS_ORDEN"]
    ahora = db.query_one("SELECT NOW() AS ahora")["ahora"]
    return (ahora - orden["creado_en"]).total_seconds() <= minutos * 60


# ---------------------------------------------------------------- operaciones de la API

def crear_orden(empresa_id: int, usuario_id: int, monto_clp: Decimal) -> dict[str, Any]:
    """POST /v2/checkout/orders: registra una orden por el total de la venta."""
    monto_clp = Decimal(monto_clp)
    if monto_clp <= 0:
        raise ErrorNegocio("El total a cobrar con PayPal debe ser mayor que cero.")
    orden_id = _id()
    with db.transaccion() as cur:
        cur.execute(
            """INSERT INTO paypal_ordenes (orden_id, empresa_id, usuario_id, monto_clp, monto_usd, tasa_cambio)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (orden_id, empresa_id, usuario_id, monto_clp, a_dolares(monto_clp), tasa()),
        )
    return obtener(orden_id)


def obtener(orden_id: str) -> dict[str, Any] | None:
    """GET /v2/checkout/orders/{id}"""
    return db.query_one("SELECT * FROM paypal_ordenes WHERE orden_id = %s", (str(orden_id or "")[:17],))


def aprobar(orden_id: str, email: str, password: str) -> dict[str, Any]:
    """El comprador inicia sesión en la página simulada y aprueba el pago."""
    email = (email or "").strip().lower()
    with db.transaccion() as cur:
        cur.execute("SELECT * FROM paypal_ordenes WHERE orden_id = %s FOR UPDATE", (orden_id,))
        orden = cur.fetchone()
        if orden is None:
            raise ErrorNegocio("La orden de pago no existe.")
        if orden["estado"] == "APPROVED":
            return orden
        if orden["estado"] != "CREATED":
            raise ErrorNegocio("Esta orden ya no se puede pagar.")
        if not _vigente(orden):
            cur.execute("UPDATE paypal_ordenes SET estado = 'VOIDED' WHERE id = %s", (orden["id"],))
            raise ErrorNegocio("La orden de pago expiró. Vuelve a iniciar el cobro desde la caja.")
        cuenta = CUENTAS_SANDBOX.get(email)
        if cuenta is None or not secrets.compare_digest(cuenta[0], password or ""):
            raise ErrorNegocio("Correo o contraseña de PayPal incorrectos.")
        if cuenta[1] == "RECHAZAR":
            raise ErrorNegocio("PayPal rechazó el pago: fondos insuficientes (INSTRUMENT_DECLINED). Usa otra cuenta.")
        cur.execute(
            """UPDATE paypal_ordenes SET estado = 'APPROVED', pagador_email = %s, pagador_id = %s, aprobado_en = NOW()
               WHERE id = %s""",
            (email, _id(13), orden["id"]),
        )
    return obtener(orden_id)


def cancelar(orden_id: str, empresa_id: int | None = None) -> dict[str, Any] | None:
    """El comprador cierra el pago o el vendedor lo cancela desde la caja."""
    with db.transaccion() as cur:
        filtro, params = ("AND empresa_id = %s", (orden_id, empresa_id)) if empresa_id else ("", (orden_id,))
        cur.execute(
            f"UPDATE paypal_ordenes SET estado = 'VOIDED' WHERE orden_id = %s {filtro} AND estado IN ('CREATED','APPROVED')",
            params,
        )
    return obtener(orden_id)


def validar_captura(cur, orden_id: str, empresa_id: int, monto_clp: Decimal | None = None) -> tuple[dict[str, Any], str]:
    """Primera mitad de POST /v2/checkout/orders/{id}/capture, dentro de la transacción que recibe.

    Bloquea la orden (FOR UPDATE) y verifica que sea del comercio, esté aprobada, vigente y,
    si se indica, que sea por el mismo monto. Devuelve la orden y el ID de captura a usar.
    Si la venta falla después (por ejemplo, falta stock), el ROLLBACK deja la orden
    aprobada y sin capturar: al cliente no se le cobra.
    """
    cur.execute(
        "SELECT * FROM paypal_ordenes WHERE orden_id = %s AND empresa_id = %s FOR UPDATE",
        (str(orden_id or "")[:17], empresa_id),
    )
    orden = cur.fetchone()
    if orden is None:
        raise ErrorNegocio("No se encontró el pago PayPal de esta venta.")
    if orden["estado"] == "COMPLETED":
        raise ErrorNegocio("Este pago PayPal ya fue usado en otra venta.")
    if orden["estado"] == "VOIDED":
        raise ErrorNegocio("El pago PayPal fue cancelado. Vuelve a cobrar.")
    if orden["estado"] != "APPROVED":
        raise ErrorNegocio("El cliente aún no aprueba el pago en PayPal.")
    if not _vigente(orden):
        raise ErrorNegocio("El pago PayPal expiró. Vuelve a cobrar.")
    if monto_clp is not None and Decimal(orden["monto_clp"]) != Decimal(monto_clp):
        raise ErrorNegocio("El total de la venta cambió después de aprobar el pago en PayPal. Vuelve a cobrar.")
    return orden, _id()


def registrar_captura(cur, orden: dict[str, Any], captura_id: str, venta_id: int | None) -> None:
    """Segunda mitad de la captura: deja la orden COMPLETED y ligada a la venta."""
    cur.execute(
        """UPDATE paypal_ordenes SET estado = 'COMPLETED', captura_id = %s, venta_id = %s, capturado_en = NOW()
           WHERE id = %s AND estado = 'APPROVED'""",
        (captura_id, venta_id, orden["id"]),
    )


def capturar(orden_id: str, empresa_id: int) -> dict[str, Any]:
    """Captura directa (API REST del sandbox), sin venta asociada."""
    with db.transaccion() as cur:
        orden, captura_id = validar_captura(cur, orden_id, empresa_id)
        registrar_captura(cur, orden, captura_id, None)
    return obtener(orden_id)


# ---------------------------------------------------------------- formato JSON de PayPal

def como_json(orden: dict[str, Any], base_url: str = "") -> dict[str, Any]:
    """Representación de la orden con la misma forma que la respuesta de PayPal Orders API v2."""
    estado = orden["estado"]
    datos: dict[str, Any] = {
        "id": orden["orden_id"],
        "intent": "CAPTURE",
        "status": estado,
        "create_time": _iso(orden["creado_en"]),
        "purchase_units": [{
            "reference_id": f"contabox-{orden['empresa_id']}",
            "description": "Compra en ContaBox",
            "amount": {"currency_code": "USD", "value": f"{orden['monto_usd']:.2f}"},
            "custom_id": f"CLP {orden['monto_clp']:.0f} (tasa {orden['tasa_cambio']:.2f})",
        }],
        "links": [
            {"href": f"{base_url}/paypal-sandbox/v2/checkout/orders/{orden['orden_id']}", "rel": "self", "method": "GET"},
            {"href": f"{base_url}/paypal-sandbox/checkoutnow?token={orden['orden_id']}", "rel": "approve", "method": "GET"},
            {"href": f"{base_url}/paypal-sandbox/v2/checkout/orders/{orden['orden_id']}/capture", "rel": "capture",
             "method": "POST"},
        ],
    }
    if orden.get("pagador_email"):
        datos["payer"] = {"email_address": orden["pagador_email"], "payer_id": orden["pagador_id"]}
    if estado == "COMPLETED":
        datos["purchase_units"][0]["payments"] = {"captures": [{
            "id": orden["captura_id"], "status": "COMPLETED",
            "amount": {"currency_code": "USD", "value": f"{orden['monto_usd']:.2f}"},
            "create_time": _iso(orden.get("capturado_en")),
        }]}
    return datos


def _iso(valor: datetime | None) -> str | None:
    return valor.strftime("%Y-%m-%dT%H:%M:%SZ") if valor else None
