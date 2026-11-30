"""Controlador de autenticación: login, registros, recuperación y cambio de contraseña, y plan vencido."""
from __future__ import annotations

import time

from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, session, url_for

from .. import db
from ..acceso import INICIO_POR_ROL, plan_vigente
from ..auditoria import auditar
from ..errors import ErrorNegocio
from ..services import cuentas, recuperacion
from ..utils.rut import normalizar_rut

bp = Blueprint("auth", __name__)


def _empresa_marca():
    """Empresa cuyo logo y nombre se muestran en el login (?empresa=RUT)."""
    rut = normalizar_rut(request.args.get("empresa", ""))
    return db.query_one("SELECT rut, nombre_fantasia, logo_url FROM empresas WHERE rut = %s", (rut,)) if rut else None


def _iniciar_sesion(usuario_id: int) -> None:
    session.clear()
    session.permanent = True
    session["usuario_id"] = usuario_id


@bp.route("/")
def index():
    if g.usuario:
        return redirect(url_for(INICIO_POR_ROL[g.usuario["rol"]]))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.usuario:
        return redirect(url_for(INICIO_POR_ROL[g.usuario["rol"]]))
    marca = _empresa_marca()
    if request.method == "POST":
        identificador = request.form.get("identificador", "")
        try:
            usuario = cuentas.autenticar(identificador, request.form.get("password", ""))
        except ErrorNegocio as error:
            flash(str(error), "danger")
            return render_template("auth/login.html", identificador=identificador, marca=marca)
        _iniciar_sesion(usuario["id"])
        siguiente = request.args.get("next", "")
        if siguiente.startswith("/") and not siguiente.startswith("//"):
            return redirect(siguiente)
        rol = {1: "ADMIN", 2: "BODEGUERO", 3: "VENDEDOR"}[usuario["rol_id"]]
        return redirect(url_for(INICIO_POR_ROL[rol]))
    return render_template("auth/login.html", marca=marca)


@bp.route("/logout")
def logout():
    if g.usuario:
        with db.transaccion() as cur:
            auditar(cur, "LOGOUT", "usuarios", g.usuario["id"])
        rut_empresa = g.empresa["rut"]
    else:
        rut_empresa = None
    session.clear()
    flash("Sesión cerrada.", "info")
    return redirect(url_for("auth.login", empresa=rut_empresa) if rut_empresa else url_for("auth.login"))


@bp.route("/registro/empleador", methods=["GET", "POST"])
def registro_empleador():
    if g.usuario:
        return redirect(url_for("auth.index"))
    if request.method == "POST":
        try:
            usuario_id = cuentas.registrar_empresa(request.form)
        except ErrorNegocio as error:
            flash(str(error), "danger")
            return render_template("auth/registro_empleador.html", form=request.form, preguntas=recuperacion.PREGUNTAS)
        _iniciar_sesion(usuario_id)
        flash("¡Bienvenido a ContaBox! Tu mes gratis ya está activo.", "success")
        return redirect(url_for("admin.dashboard"))
    return render_template("auth/registro_empleador.html", form={}, preguntas=recuperacion.PREGUNTAS)


@bp.route("/registro/trabajador", methods=["GET", "POST"])
def registro_trabajador():
    if g.usuario:
        return redirect(url_for("auth.index"))
    marca = _empresa_marca()
    if request.method == "POST":
        try:
            cuentas.solicitar_ingreso(request.form)
        except ErrorNegocio as error:
            flash(str(error), "danger")
            return render_template("auth/registro_trabajador.html", form=request.form, marca=marca)
        flash("Solicitud enviada. Podrás ingresar cuando el administrador la apruebe.", "success")
        return redirect(url_for("auth.login", empresa=marca["rut"]) if marca else url_for("auth.login"))
    form = {"nombre_empresa": marca["nombre_fantasia"], "rut_empresa": marca["rut"]} if marca else {}
    return render_template("auth/registro_trabajador.html", form=form, marca=marca)


# ---------------------------------------------------------------------------
# ¿Olvidaste tu contraseña? (solo empleadores)
# Paso 1: RUT, nombre y apellido.  Paso 2: las dos preguntas de seguridad.
# Paso 3: nueva contraseña dos veces.  El avance se guarda en la sesión por 10 minutos.
# ---------------------------------------------------------------------------
VIGENCIA_RECUPERACION = 600


def _estado_recuperacion() -> dict | None:
    estado = session.get("recuperar")
    if not estado or time.time() - estado.get("inicio", 0) > VIGENCIA_RECUPERACION:
        session.pop("recuperar", None)
        return None
    return estado


@bp.route("/recuperar", methods=["GET", "POST"])
def recuperar():
    if g.usuario:
        return redirect(url_for("auth.index"))
    estado = _estado_recuperacion()
    paso = estado["paso"] if estado else "datos"
    if request.method == "GET" and request.args.get("reiniciar"):
        session.pop("recuperar", None)
        return redirect(url_for("auth.recuperar"))

    if request.method == "POST":
        try:
            if paso == "datos":
                cuenta = recuperacion.identificar(
                    request.form.get("rut", ""), request.form.get("nombre", ""), request.form.get("apellido", "")
                )
                session["recuperar"] = {"paso": "preguntas", "inicio": time.time(), **cuenta}
            elif paso == "preguntas":
                try:
                    recuperacion.verificar_respuestas(
                        estado["usuario_id"], request.form.get("respuesta_1", ""), request.form.get("respuesta_2", "")
                    )
                except ErrorNegocio:
                    session.pop("recuperar", None)  # hay que volver a empezar
                    raise
                session["recuperar"] = {**estado, "paso": "nueva"}
            else:
                recuperacion.restablecer_password(
                    estado["usuario_id"], request.form.get("password", ""), request.form.get("password2", "")
                )
                session.clear()
                flash("Contraseña actualizada. Inicia sesión con tu nueva contraseña.", "success")
                return redirect(url_for("auth.login"))
        except ErrorNegocio as error:
            flash(str(error), "danger")
            if paso == "datos":
                return render_template("auth/recuperar.html", paso="datos", form=request.form)
        return redirect(url_for("auth.recuperar"))

    estado = _estado_recuperacion()
    textos = {}
    if estado and estado["paso"] == "preguntas":
        textos = {n: recuperacion.PREGUNTAS[estado[f"pregunta_{n}"]] for n in (1, 2)}
    return render_template("auth/recuperar.html", paso=estado["paso"] if estado else "datos", form={}, textos=textos)


@bp.route("/cambiar-password", methods=["GET", "POST"])
def cambiar_password():
    if g.usuario is None:
        return redirect(url_for("auth.login"))
    if request.method == "POST":
        try:
            cuentas.cambiar_password(
                g.usuario, request.form.get("actual", ""), request.form.get("nueva", ""), request.form.get("nueva2", "")
            )
        except ErrorNegocio as error:
            flash(str(error), "danger")
            return render_template("auth/cambiar_password.html")
        flash("Contraseña actualizada.", "success")
        return redirect(url_for("auth.index"))
    return render_template("auth/cambiar_password.html")


@bp.route("/plan-vencido")
def plan_vencido():
    if g.usuario is None:
        return redirect(url_for("auth.login"))
    if plan_vigente(g.empresa):
        return redirect(url_for("auth.index"))
    return render_template("auth/plan_vencido.html")


@bp.route("/salud")
def salud():
    """Health check para el monitoreo (Gestión de Disponibilidad): verifica la app y la conexión a MySQL."""
    inicio = time.perf_counter()
    try:
        fila = db.query_one("SELECT VERSION() AS version, COUNT(*) AS tablas FROM information_schema.tables "
                            "WHERE table_schema = DATABASE()")
    except Exception:  # base caída: el monitoreo recibe 503 y dispara la alerta
        return jsonify(estado="error", base_datos="sin conexión"), 503
    return jsonify(estado="ok", base_datos="ok", motor=f"MySQL {fila['version']}", tablas=int(fila["tablas"]),
                   tiempo_ms=round((time.perf_counter() - inicio) * 1000, 1))
