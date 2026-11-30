"""Pruebas de los medios de pago de la caja y de la pasarela PayPal simulada (sandbox local)."""
import base64
import json
import re
from decimal import Decimal

import pymysql
import pytest

from app import db
from tests import flujo_completo as F

app = F.app
v, b, ac = F.v, F.b, F.ac  # vendedor, bodeguero y administrador de "Almacén Don Pepe"
RUT_EMPRESA = "76123456-0"


def q(sql, p=()):
    return F.q(sql, p)


@pytest.fixture(scope="module", autouse=True)
def stock_paypal():
    """Producto propio de estas pruebas con 20 unidades en tienda."""
    b.post("/bodega/lotes", data=dict(codigo_sku="PPAL", nombre="Audífonos PayPal", categoria_id=F.CAT["Tecnología"],
                                      marca="Sony", numero_lote="PP1", cantidad_bultos="20", modo_costo="UNITARIO",
                                      costo="20000", precio_venta="47500"))
    b.post("/bodega/transferencias", data=dict(codigo_sku="PPAL", cantidad="20"))


def stock():
    return q("SELECT i.stock_tienda FROM inventario i JOIN productos p ON p.id=i.producto_id WHERE p.codigo_sku='PPAL'")[0]["stock_tienda"]


def items(cantidad=2):
    return json.dumps([{"sku": "PPAL", "cantidad": cantidad}])


def crear_orden(cantidad=2, descuento="0"):
    r = v.post("/ventas/api/paypal/orden", data={"items": items(cantidad), "descuento": descuento})
    assert r.status_code == 201, r.text
    return r.get_json()


def aprobar(orden_id, email="comprador@sandbox.contabox.cl", password="sandbox123"):
    return app.test_client().post(f"/paypal-sandbox/checkoutnow?token={orden_id}",
                                  data={"email": email, "password": password, "accion": "pagar"})


def confirmar(orden_id=None, cantidad=2, medio="PAYPAL"):
    datos = {"items": items(cantidad), "medio_pago": medio, "tipo_documento": "BOLETA", "descuento": "0"}
    if orden_id:
        datos["paypal_orden"] = orden_id
    return v.post("/ventas/api/confirmar", data=datos)


# --- medios de pago de la caja
def test_caja_ofrece_solo_efectivo_debito_y_paypal():
    html = v.get("/ventas/").text
    medios = re.findall(r'name="medio_pago" id="mp-(\w+)"', html)
    assert medios == ["EFECTIVO", "DEBITO", "PAYPAL"]
    assert "Efectivo recibido" in html and "panelPaypal" in html


@pytest.mark.parametrize("medio", ["CREDITO", "TRANSFERENCIA", "BITCOIN"])
def test_medios_antiguos_rechazados(medio):
    r = confirmar(medio=medio)
    assert r.status_code == 409 and "medio de pago" in r.get_json()["error"]


def test_efectivo_y_debito_siguen_funcionando():
    for medio in ("EFECTIVO", "DEBITO"):
        r = confirmar(medio=medio, cantidad=1)
        assert r.status_code == 200, r.text


def test_paypal_sin_orden_rechazado():
    r = confirmar(None)
    assert r.status_code == 409 and "PayPal" in r.get_json()["error"]


# --- flujo completo PayPal
def test_flujo_paypal_completo():
    orden = crear_orden(2)
    assert orden["estado"] == "CREATED" and len(orden["orden_id"]) == 17
    assert orden["monto_clp"] == 95000 and orden["monto_usd"] == 100.0  # 95.000 / 950
    antes = stock()

    # Sin aprobación del cliente no se puede vender
    r = confirmar(orden["orden_id"])
    assert r.status_code == 409 and "aún no aprueba" in r.get_json()["error"]

    # Página de pago del cliente
    pagina = app.test_client().get(orden["url_aprobacion"])
    assert pagina.status_code == 200 and "USD 100.00" in pagina.text and "no se realizan cobros reales" in pagina.text
    assert "Clave" in pagina.text or "sandbox123" in pagina.text

    # Credenciales incorrectas y cuenta sin fondos
    assert "incorrectos" in aprobar(orden["orden_id"], password="mala").text
    assert "fondos insuficientes" in aprobar(orden["orden_id"], email="sin.fondos@sandbox.contabox.cl").text
    assert v.get(f"/ventas/api/paypal/orden/{orden['orden_id']}").get_json()["estado"] == "CREATED"

    # Aprobación
    r = aprobar(orden["orden_id"])
    assert "Pago aprobado" in r.text and "postMessage" in r.text
    estado = v.get(f"/ventas/api/paypal/orden/{orden['orden_id']}").get_json()
    assert estado["estado"] == "APPROVED" and estado["pagador"] == "comprador@sandbox.contabox.cl"

    # Si el carrito cambia, el monto no calza: se rechaza y NO se captura (rollback)
    r = confirmar(orden["orden_id"], cantidad=1)
    assert r.status_code == 409 and "cambió" in r.get_json()["error"]
    assert stock() == antes
    assert q("SELECT estado FROM paypal_ordenes WHERE orden_id=%s", (orden["orden_id"],))[0]["estado"] == "APPROVED"

    # Venta confirmada: captura en la misma transacción
    r = confirmar(orden["orden_id"])
    assert r.status_code == 200, r.text
    venta = q("SELECT * FROM ventas WHERE medio_pago='PAYPAL' ORDER BY id DESC LIMIT 1")[0]
    pago = q("SELECT * FROM paypal_ordenes WHERE orden_id=%s", (orden["orden_id"],))[0]
    assert pago["estado"] == "COMPLETED" and pago["venta_id"] == venta["id"]
    assert venta["referencia_pago"] == pago["captura_id"] and len(pago["captura_id"]) == 17
    assert venta["monto_total"] == Decimal("95000.00") and stock() == antes - 2
    aud = q("SELECT detalle FROM auditoria WHERE entidad='ventas' AND entidad_id=%s", (venta["id"],))[0]["detalle"]
    assert pago["captura_id"] in aud

    # La misma orden no sirve para otra venta
    r = confirmar(orden["orden_id"])
    assert r.status_code == 409 and "ya fue usado" in r.get_json()["error"]

    # Boleta, historial y PDF muestran el pago
    boleta = v.get(f"/ventas/{venta['id']}").text
    assert pago["captura_id"] in boleta and "no hace falta adjuntar comprobante" in boleta
    assert "PayPal ✓" in v.get("/ventas/historial").text
    pdf = v.get(f"/ventas/{venta['id']}/pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF")


def test_cancelacion_desde_caja():
    orden = crear_orden(1)
    r = v.post(f"/ventas/api/paypal/orden/{orden['orden_id']}/cancelar")
    assert r.get_json()["estado"] == "VOIDED"
    assert "ya no se puede pagar" in aprobar(orden["orden_id"]).text
    assert "cancelado" in confirmar(orden["orden_id"], cantidad=1).get_json()["error"]


def test_cancelacion_del_cliente():
    orden = crear_orden(1)
    r = app.test_client().post(f"/paypal-sandbox/checkoutnow?token={orden['orden_id']}", data={"accion": "cancelar"})
    assert "Pago cancelado" in r.text
    assert q("SELECT estado FROM paypal_ordenes WHERE orden_id=%s", (orden["orden_id"],))[0]["estado"] == "VOIDED"


def test_orden_sin_stock_no_se_crea():
    r = v.post("/ventas/api/paypal/orden", data={"items": items(999)})
    assert r.status_code == 409 and "Stock insuficiente" in r.get_json()["error"]


def test_orden_de_otra_empresa_no_es_visible():
    orden = crear_orden(1)
    otra = app.test_client()
    otra.post("/registro/empleador", data=dict(
        nombre_fantasia="Otra Tienda", razon_social="Otra SpA", rut="76.543.210-3", nombre="Eva", apellido="Lagos",
        email="eva@otra.cl", password="clave1234", password2="clave1234", pregunta_1="MASCOTA", respuesta_1="Kira",
        pregunta_2="CIUDAD", respuesta_2="Talca"))
    assert otra.get("/ventas/").status_code == 200  # sesión válida en la otra empresa
    assert otra.get(f"/ventas/api/paypal/orden/{orden['orden_id']}").status_code == 404
    assert otra.post(f"/ventas/api/paypal/orden/{orden['orden_id']}/cancelar").status_code == 404


def test_bodeguero_no_crea_ordenes():
    assert b.post("/ventas/api/paypal/orden", data={"items": items(1)}).status_code == 403


def test_orden_expirada():
    orden = crear_orden(1)
    aprobar(orden["orden_id"])
    with app.app_context():
        with db.transaccion() as cur:
            cur.execute("UPDATE paypal_ordenes SET creado_en = NOW() - INTERVAL 2 HOUR WHERE orden_id=%s",
                        (orden["orden_id"],))
    assert "expiró" in confirmar(orden["orden_id"], cantidad=1).get_json()["error"]


# --- API REST del sandbox (forma de PayPal Orders API v2)
def _token(cliente="sb-contabox-cliente", secreto="sb-contabox-secreto", comercio=RUT_EMPRESA):
    basic = base64.b64encode(f"{cliente}:{secreto}".encode()).decode()
    return app.test_client().post("/paypal-sandbox/v1/oauth2/token", headers={"Authorization": f"Basic {basic}"},
                                  data={"grant_type": "client_credentials", "comercio": comercio})


def test_api_rest_token_invalido():
    assert _token(secreto="malo").status_code == 401
    assert _token(comercio="11111111-1").status_code == 400
    c = app.test_client()
    assert c.post("/paypal-sandbox/v2/checkout/orders", json={}).status_code == 401
    assert c.get("/paypal-sandbox/v2/checkout/orders/X",
                 headers={"Authorization": "Bearer falso"}).status_code == 401


def test_api_rest_ciclo_completo():
    t = _token()
    assert t.status_code == 200 and t.get_json()["token_type"] == "Bearer"
    cab = {"Authorization": f"Bearer {t.get_json()['access_token']}"}
    c = app.test_client()
    r = c.post("/paypal-sandbox/v2/checkout/orders", headers=cab,
               json={"intent": "CAPTURE", "purchase_units": [{"amount": {"currency_code": "USD", "value": "10.00"}}]})
    assert r.status_code == 201
    orden = r.get_json()
    assert orden["status"] == "CREATED" and orden["purchase_units"][0]["amount"]["value"] == "10.00"
    aprobar_url = next(l["href"] for l in orden["links"] if l["rel"] == "approve")
    assert "/paypal-sandbox/checkoutnow?token=" in aprobar_url
    r = c.post(f"/paypal-sandbox/v2/checkout/orders/{orden['id']}/capture", headers=cab)
    assert r.status_code == 422 and r.get_json()["details"][0]["issue"] == "ORDER_NOT_APPROVED"
    aprobar(orden["id"])
    assert c.get(f"/paypal-sandbox/v2/checkout/orders/{orden['id']}", headers=cab).get_json()["status"] == "APPROVED"
    r = c.post(f"/paypal-sandbox/v2/checkout/orders/{orden['id']}/capture", headers=cab)
    assert r.status_code == 201
    captura = r.get_json()["purchase_units"][0]["payments"]["captures"][0]
    assert r.get_json()["status"] == "COMPLETED" and captura["status"] == "COMPLETED"


def test_api_rest_sin_csrf_pero_checkout_con_csrf():
    """La API usa token Bearer (sin CSRF); la página de pago sí exige el token CSRF del formulario."""
    from app import create_app
    app_csrf = create_app()
    orden = crear_orden(1)
    r = app_csrf.test_client().post(f"/paypal-sandbox/checkoutnow?token={orden['orden_id']}",
                                    data={"email": "comprador@sandbox.contabox.cl", "password": "sandbox123"})
    assert r.status_code == 400
    assert q("SELECT estado FROM paypal_ordenes WHERE orden_id=%s", (orden["orden_id"],))[0]["estado"] == "CREATED"


# --- reglas en la base de datos
def test_referencia_paypal_inmutable():
    with app.app_context():
        conexion = db.get_db()
        with pytest.raises(pymysql.err.OperationalError, match="RN06"):
            with conexion.cursor() as cur:
                cur.execute("UPDATE ventas SET referencia_pago='ALTERADO' WHERE medio_pago='PAYPAL' LIMIT 1")
        conexion.rollback()


def test_check_medio_pago_en_bd():
    with app.app_context():
        conexion = db.get_db()
        with pytest.raises(pymysql.err.MySQLError):
            with conexion.cursor() as cur:
                cur.execute("SELECT id, empresa_id, trabajador_id FROM ventas LIMIT 1")
                fila = cur.fetchone()
                cur.execute(
                    """INSERT INTO ventas (empresa_id, trabajador_id, tipo_documento, folio, subtotal, monto_total,
                       monto_neto, monto_iva, costo_total, medio_pago) VALUES (%s,%s,'BOLETA',99999,1,1,1,0,1,'CREDITO')""",
                    (fila["empresa_id"], fila["trabajador_id"]))
        conexion.rollback()
