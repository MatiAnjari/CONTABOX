"""Pruebas de seguridad (OWASP Top 10 / ISO 27001) y de las reglas que viven en la base de datos."""
import re

import pymysql
import pytest

from app import create_app, db

from tests import flujo_completo  # garantiza datos: empresas, ventas, auditoría

app_csrf = create_app()  # CSRF ACTIVADO, como en producción
app = flujo_completo.app


def _sql(sentencia, params=()):
    with app.app_context():
        conexion = db.get_db()
        with conexion.cursor() as cur:
            cur.execute(sentencia, params)
        conexion.rollback()


def _login(cliente, identificador, password):
    pagina = cliente.get("/login").text
    token = re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)
    return cliente.post("/login", data=dict(identificador=identificador, password=password, csrf_token=token))


# --- A01 Broken Access Control
def test_sin_sesion_redirige_al_login():
    r = app_csrf.test_client().get("/admin/")
    assert r.status_code == 302 and "/login" in r.location


def test_api_sin_sesion_responde_401():
    assert app_csrf.test_client().get("/ventas/api/productos").status_code == 401


def test_comprobantes_privados_no_son_publicos():
    c = app_csrf.test_client()
    assert c.get("/static/../archivos_privados/comprobantes/x.png").status_code == 404
    assert c.get("/archivos_privados/comprobantes/x.png").status_code == 404


# --- A03 Injection
@pytest.mark.parametrize("ataque", ["' OR '1'='1' -- ", "admin@demo.cl' -- ", "\" OR \"\"=\"", "1; DROP TABLE usuarios; --"])
def test_inyeccion_sql_en_login_no_entra(ataque):
    c = app_csrf.test_client()
    r = _login(c, ataque, "x' OR '1'='1")
    assert r.status_code == 200 and "incorrect" in r.text.lower()
    with c.session_transaction() as s:
        assert "usuario_id" not in s
    _sql("SELECT COUNT(*) FROM usuarios")  # la tabla sigue existiendo


# --- A05 / CSRF
def test_post_sin_token_csrf_es_rechazado():
    r = app_csrf.test_client().post("/login", data=dict(identificador="x", password="y"))
    assert r.status_code == 400


def test_cookie_de_sesion_httponly_y_samesite():
    r = app_csrf.test_client().get("/login")
    cookie = r.headers.get("Set-Cookie", "")
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


# --- A07 Identification and Authentication Failures
def test_login_valido_con_csrf():
    c = app_csrf.test_client()
    r = _login(c, "11111111-1", "bodega123")
    assert r.status_code == 302


def test_contrasenas_guardadas_solo_como_hash_bcrypt():
    with app.app_context():
        filas = db.query("SELECT password_hash FROM usuarios")
    assert filas and all(f["password_hash"].startswith("$2b$12$") for f in filas)


def test_respuestas_de_seguridad_guardadas_como_hash():
    with app.app_context():
        filas = db.query("SELECT respuesta_1_hash, respuesta_2_hash FROM seguridad_usuarios")
    assert filas and all(f["respuesta_1_hash"].startswith("$2b$") and f["respuesta_2_hash"].startswith("$2b$") for f in filas)


# --- Reglas en la base de datos (RN03, RN05, RN06)
def test_trigger_impide_modificar_venta_confirmada():
    with pytest.raises(pymysql.err.OperationalError, match="RN06"):
        _sql("UPDATE ventas SET monto_total = 1 WHERE estado = 'CONFIRMADA' LIMIT 1")


def test_trigger_impide_borrar_ventas():
    with pytest.raises(pymysql.err.OperationalError, match="RN06"):
        _sql("DELETE FROM ventas LIMIT 1")


def test_trigger_impide_borrar_auditoria():
    with pytest.raises(pymysql.err.OperationalError):
        _sql("DELETE FROM auditoria LIMIT 1")


def test_check_impide_stock_negativo():
    with pytest.raises(pymysql.err.OperationalError) as error:
        _sql("UPDATE inventario SET stock_tienda = -1 LIMIT 1")
    assert error.value.args[0] == 3819  # Check constraint 'ck_inventario_tienda' is violated


def test_check_impide_lote_con_mas_disponible_que_ingresado():
    with pytest.raises(pymysql.err.OperationalError) as error:
        _sql("UPDATE lotes SET cantidad_disponible = cantidad_ingresada + 1 LIMIT 1")
    assert error.value.args[0] == 3819
