"""Rutas del PayPal simulado (sandbox local).

API REST con la forma de PayPal (para probarla con Postman o curl):
    POST /paypal-sandbox/v1/oauth2/token                    (Basic client_id:secret, campo comercio=RUT)
    POST /paypal-sandbox/v2/checkout/orders                 (Bearer) crea una orden
    GET  /paypal-sandbox/v2/checkout/orders/<id>            (Bearer) consulta la orden
    POST /paypal-sandbox/v2/checkout/orders/<id>/capture    (Bearer) captura una orden aprobada

Página que ve el cliente para pagar (se abre en una ventana desde la caja):
    GET/POST /paypal-sandbox/checkoutnow?token=<id>
"""
from __future__ import annotations

import base64
import secrets
from decimal import Decimal, InvalidOperation

from flask import Blueprint, current_app, jsonify, render_template, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from .. import db
from ..errors import ErrorNegocio
from ..utils.rut import normalizar_rut
from . import servicio

bp = Blueprint("paypal_sandbox", __name__)
DURACION_TOKEN = 9 * 3600  # PayPal entrega tokens de ~9 horas


def _firmador() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="paypal-sandbox")


def _error(estado: int, nombre: str, mensaje: str, issue: str | None = None):
    cuerpo = {"name": nombre, "message": mensaje, "debug_id": secrets.token_hex(6)}
    if issue:
        cuerpo["details"] = [{"issue": issue, "description": mensaje}]
    return jsonify(cuerpo), estado


def _empresa_del_token() -> int | None:
    cabecera = request.headers.get("Authorization", "")
    if not cabecera.startswith("Bearer "):
        return None
    try:
        return int(_firmador().loads(cabecera[7:], max_age=DURACION_TOKEN)["empresa_id"])
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        return None


# ---------------------------------------------------------------- API REST

@bp.route("/v1/oauth2/token", methods=["POST"])
def token():
    """Entrega un access token. Credenciales: PAYPAL_CLIENT_ID / PAYPAL_CLIENT_SECRET del .env."""
    try:
        cliente, secreto = base64.b64decode(request.headers.get("Authorization", "")[6:]).decode().split(":", 1)
    except (ValueError, UnicodeDecodeError):
        return _error(401, "invalid_client", "Envía las credenciales con autenticación Basic.")
    if not (secrets.compare_digest(cliente, current_app.config["PAYPAL_CLIENT_ID"])
            and secrets.compare_digest(secreto, current_app.config["PAYPAL_CLIENT_SECRET"])):
        return _error(401, "invalid_client", "Client Authentication failed")
    if request.form.get("grant_type") != "client_credentials":
        return _error(400, "unsupported_grant_type", "Usa grant_type=client_credentials.")
    rut = normalizar_rut(request.form.get("comercio", ""))
    empresa = db.query_one("SELECT id FROM empresas WHERE rut = %s", (rut,)) if rut else None
    if empresa is None:
        return _error(400, "invalid_request", "Indica en 'comercio' el RUT de una empresa registrada en ContaBox.")
    return jsonify(access_token=_firmador().dumps({"empresa_id": empresa["id"]}), token_type="Bearer",
                   app_id="APP-CONTABOX-SANDBOX", expires_in=DURACION_TOKEN, scope="https://uri.paypal.com/services/payments")


@bp.route("/v2/checkout/orders", methods=["POST"])
def crear():
    empresa_id = _empresa_del_token()
    if empresa_id is None:
        return _error(401, "AUTHENTICATION_FAILURE", "Token de acceso inválido o vencido.")
    datos = request.get_json(silent=True) or {}
    try:
        monto = (datos.get("purchase_units") or [{}])[0].get("amount") or {}
        moneda = str(monto.get("currency_code", "CLP")).upper()
        valor = Decimal(str(monto.get("value")))
    except (InvalidOperation, AttributeError, IndexError, TypeError):
        return _error(400, "INVALID_REQUEST", "purchase_units[0].amount.value es obligatorio.", "MISSING_REQUIRED_PARAMETER")
    if moneda not in ("CLP", "USD"):
        return _error(422, "UNPROCESSABLE_ENTITY", "Moneda no soportada en el sandbox.", "CURRENCY_NOT_SUPPORTED")
    monto_clp = (valor * servicio.tasa()).quantize(Decimal("1")) if moneda == "USD" else valor
    admin = db.query_one(
        """SELECT u.id FROM usuarios u JOIN roles r ON r.id = u.rol_id
           WHERE u.empresa_id = %s AND r.codigo = 'ADMIN' ORDER BY u.id LIMIT 1""", (empresa_id,))
    try:
        orden = servicio.crear_orden(empresa_id, admin["id"], monto_clp)
    except ErrorNegocio as error:
        return _error(422, "UNPROCESSABLE_ENTITY", str(error), "INVALID_PARAMETER_VALUE")
    return jsonify(servicio.como_json(orden, request.host_url.rstrip("/"))), 201


@bp.route("/v2/checkout/orders/<orden_id>", methods=["GET"])
def consultar(orden_id: str):
    empresa_id = _empresa_del_token()
    if empresa_id is None:
        return _error(401, "AUTHENTICATION_FAILURE", "Token de acceso inválido o vencido.")
    orden = servicio.obtener(orden_id)
    if orden is None or orden["empresa_id"] != empresa_id:
        return _error(404, "RESOURCE_NOT_FOUND", "La orden no existe.", "INVALID_RESOURCE_ID")
    return jsonify(servicio.como_json(orden, request.host_url.rstrip("/")))


@bp.route("/v2/checkout/orders/<orden_id>/capture", methods=["POST"])
def capturar(orden_id: str):
    empresa_id = _empresa_del_token()
    if empresa_id is None:
        return _error(401, "AUTHENTICATION_FAILURE", "Token de acceso inválido o vencido.")
    try:
        orden = servicio.capturar(orden_id, empresa_id)
    except ErrorNegocio as error:
        return _error(422, "UNPROCESSABLE_ENTITY", str(error), "ORDER_NOT_APPROVED")
    return jsonify(servicio.como_json(orden, request.host_url.rstrip("/"))), 201


# ---------------------------------------------------------------- página de pago del cliente

@bp.route("/checkoutnow", methods=["GET", "POST"])
def checkout():
    orden_id = request.values.get("token", "")
    orden = servicio.obtener(orden_id)
    if orden is None:
        return render_template("paypal/checkout.html", orden=None, error="La orden de pago no existe."), 404
    empresa = db.query_one("SELECT nombre_fantasia, razon_social FROM empresas WHERE id = %s", (orden["empresa_id"],))
    error = None
    if request.method == "POST":
        try:
            if request.form.get("accion") == "cancelar":
                orden = servicio.cancelar(orden_id)
            else:
                orden = servicio.aprobar(orden_id, request.form.get("email", ""), request.form.get("password", ""))
        except ErrorNegocio as e:
            error = str(e)
            orden = servicio.obtener(orden_id)
    return render_template("paypal/checkout.html", orden=orden, empresa=empresa, error=error,
                           cuentas=servicio.CUENTAS_SANDBOX)
