"""Preguntas de seguridad del empleador y recuperación de contraseña.

Flujo de "¿Olvidaste tu contraseña?":
  1. identificar(): RUT, nombre y apellido de una cuenta de administrador activa.
  2. verificar_respuestas(): las dos preguntas de seguridad que eligió al registrarse.
     Tras MAX_INTENTOS respuestas equivocadas la recuperación queda bloqueada MINUTOS_BLOQUEO minutos.
  3. restablecer_password(): nueva contraseña escrita dos veces.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta
from typing import Any

from .. import db
from ..auditoria import auditar
from ..errors import ErrorNegocio
from ..security import hash_password, validar_password, verificar_password
from ..utils.rut import normalizar_rut

PREGUNTAS = {
    "MASCOTA": "Nombre de su mascota",
    "COMIDA": "Comida favorita",
    "COLOR": "Color favorito",
    "DEPORTE": "Deporte favorito",
    "CIUDAD": "Ciudad de nacimiento",
    "NUM_MASCOTAS": "Número de mascotas",
}
MAX_INTENTOS = 3
MINUTOS_BLOQUEO = 15
MENSAJE_ERROR = "Respuestas equivocadas, inténtelo más tarde."


def _normalizar(texto: Any) -> str:
    """Compara respuestas sin importar mayúsculas, tildes, signos ni espacios repetidos."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", sin_tildes.lower()).split())


def leer_preguntas(form: dict[str, Any], errores: list[str]) -> tuple[str, str, str, str]:
    """Valida las dos preguntas elegidas y sus respuestas. Devuelve (pregunta_1, respuesta_1, pregunta_2, respuesta_2)."""
    p1, p2 = form.get("pregunta_1", ""), form.get("pregunta_2", "")
    r1, r2 = _normalizar(form.get("respuesta_1")), _normalizar(form.get("respuesta_2"))
    if p1 not in PREGUNTAS or p2 not in PREGUNTAS:
        errores.append("Elige las dos preguntas de seguridad.")
    elif p1 == p2:
        errores.append("Las dos preguntas de seguridad deben ser distintas.")
    if not r1 or not r2:
        errores.append("Responde las dos preguntas de seguridad.")
    elif len(r1) > 80 or len(r2) > 80:
        errores.append("Las respuestas de seguridad admiten hasta 80 caracteres.")
    return p1, r1, p2, r2


def guardar_preguntas(cur: Any, usuario_id: int, p1: str, r1: str, p2: str, r2: str) -> None:
    """Crea o reemplaza las preguntas de seguridad del usuario (dentro de la transacción en curso)."""
    cur.execute(
        """INSERT INTO seguridad_usuarios (usuario_id, pregunta_1, respuesta_1_hash, pregunta_2, respuesta_2_hash)
           VALUES (%s, %s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE pregunta_1 = VALUES(pregunta_1), respuesta_1_hash = VALUES(respuesta_1_hash),
                                   pregunta_2 = VALUES(pregunta_2), respuesta_2_hash = VALUES(respuesta_2_hash),
                                   intentos_fallidos = 0, bloqueado_hasta = NULL""",
        (usuario_id, p1, hash_password(r1), p2, hash_password(r2)),
    )


def preguntas_de(usuario_id: int) -> dict[str, Any] | None:
    return db.query_one("SELECT pregunta_1, pregunta_2 FROM seguridad_usuarios WHERE usuario_id = %s", (usuario_id,))


def actualizar_preguntas(usuario: dict[str, Any], form: dict[str, Any]) -> None:
    """El administrador conectado cambia sus preguntas desde Configuración (pide su contraseña actual)."""
    errores: list[str] = []
    p1, r1, p2, r2 = leer_preguntas(form, errores)
    if not verificar_password(form.get("password_actual", ""), usuario["password_hash"]):
        errores.insert(0, "La contraseña actual no es correcta.")
    if errores:
        raise ErrorNegocio(" ".join(errores))
    with db.transaccion() as cur:
        guardar_preguntas(cur, usuario["id"], p1, r1, p2, r2)
        auditar(cur, "UPDATE", "seguridad_usuarios", usuario["id"], "cambio de preguntas de seguridad")


# ---------------------------------------------------------------------------
# Recuperación de contraseña
# ---------------------------------------------------------------------------
def identificar(rut: str, nombre: str, apellido: str) -> dict[str, Any]:
    """Busca la cuenta de empleador por RUT, nombre y apellido. Devuelve id y las dos preguntas."""
    rut_normal = normalizar_rut(rut)
    if not rut_normal or not _normalizar(nombre) or not _normalizar(apellido):
        raise ErrorNegocio("Ingresa tu RUT, nombre y apellido.")
    fila = db.query_one(
        """SELECT u.id, u.empresa_id, t.nombre, t.apellido, s.pregunta_1, s.pregunta_2
           FROM trabajadores t JOIN usuarios u ON u.id = t.usuario_id JOIN roles r ON r.id = u.rol_id
           LEFT JOIN seguridad_usuarios s ON s.usuario_id = u.id
           WHERE t.rut = %s AND r.codigo = 'ADMIN' AND u.estado = 'ACTIVO'""",
        (rut_normal,),
    )
    if not fila or _normalizar(fila["nombre"]) != _normalizar(nombre) or _normalizar(fila["apellido"]) != _normalizar(apellido):
        raise ErrorNegocio("Los datos no coinciden con ninguna cuenta de empleador.")
    if not fila["pregunta_1"]:
        raise ErrorNegocio("Esta cuenta no tiene preguntas de seguridad configuradas, por lo que no se puede recuperar "
                           "la contraseña desde aquí. Escribe al soporte de ContaBox.")
    return {"usuario_id": fila["id"], "pregunta_1": fila["pregunta_1"], "pregunta_2": fila["pregunta_2"]}


def verificar_respuestas(usuario_id: int, respuesta_1: str, respuesta_2: str) -> None:
    """Comprueba las dos respuestas. Si fallan suma un intento y, al llegar al máximo, bloquea por un tiempo."""
    with db.transaccion() as cur:
        cur.execute(
            """SELECT s.*, u.empresa_id FROM seguridad_usuarios s JOIN usuarios u ON u.id = s.usuario_id
               WHERE s.usuario_id = %s FOR UPDATE""",
            (usuario_id,),
        )
        fila = cur.fetchone()
        if fila is None:
            raise ErrorNegocio(MENSAJE_ERROR)
        ahora = datetime.now()
        bloqueada = fila["bloqueado_hasta"] is not None and fila["bloqueado_hasta"] > ahora
        correctas = (not bloqueada
                     and verificar_password(_normalizar(respuesta_1), fila["respuesta_1_hash"])
                     and verificar_password(_normalizar(respuesta_2), fila["respuesta_2_hash"]))
        if correctas:
            cur.execute("UPDATE seguridad_usuarios SET intentos_fallidos = 0, bloqueado_hasta = NULL WHERE usuario_id = %s",
                        (usuario_id,))
            return
        if not bloqueada:
            intentos = fila["intentos_fallidos"] + 1
            hasta = ahora + timedelta(minutes=MINUTOS_BLOQUEO) if intentos >= MAX_INTENTOS else None
            cur.execute("UPDATE seguridad_usuarios SET intentos_fallidos = %s, bloqueado_hasta = %s WHERE usuario_id = %s",
                        (0 if hasta else intentos, hasta, usuario_id))
            auditar(cur, "LOGIN_FALLIDO", "usuarios", usuario_id,
                    "recuperación de contraseña: respuestas equivocadas" + (f" (bloqueada {MINUTOS_BLOQUEO} min)" if hasta else ""),
                    empresa_id=fila["empresa_id"], usuario_id=usuario_id)
    # Fuera del bloque: el conteo de intentos queda guardado (COMMIT) antes de informar el error.
    raise ErrorNegocio(MENSAJE_ERROR)


def restablecer_password(usuario_id: int, nueva: str, confirmacion: str) -> None:
    """Guarda la nueva contraseña del empleador después de verificar sus respuestas."""
    errores = validar_password(nueva, confirmacion)
    if errores:
        raise ErrorNegocio(" ".join(errores))
    with db.transaccion() as cur:
        cur.execute("SELECT empresa_id FROM usuarios WHERE id = %s", (usuario_id,))
        empresa_id = cur.fetchone()["empresa_id"]
        cur.execute("UPDATE usuarios SET password_hash = %s, debe_cambiar_password = 0 WHERE id = %s",
                    (hash_password(nueva), usuario_id))
        auditar(cur, "UPDATE", "usuarios", usuario_id, "contraseña restablecida con preguntas de seguridad",
                empresa_id=empresa_id, usuario_id=usuario_id)
