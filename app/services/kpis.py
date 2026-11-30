"""Cálculo en tiempo real de los indicadores del dashboard del administrador.

%PPI = (Unidades físicas auditadas / Stock registrado en sistema) x 100      Meta >= 95,0 %
%PMR = (Unidades registradas en pérdidas / Unidades ingresadas por lotes) x 100   Meta <= 2,0 %
%MBO = ((Ventas totales - Costo de lotes vendidos) / Ventas totales) x 100   Meta >= 25,0 %
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from .. import db

METAS = {"ppi": 95.0, "pmr": 2.0, "mbo": 25.0}


def _pct(numerador: Any, denominador: Any) -> float | None:
    den = float(denominador or 0)
    return None if den == 0 else round(float(numerador or 0) / den * 100, 1)


def calcular(empresa_id: int, desde: str, hasta: str) -> dict[str, Any]:
    """Devuelve todos los indicadores del período [desde, hasta] (fechas 'AAAA-MM-DD')."""
    rango = (empresa_id, desde, hasta)
    periodo = "fecha_hora >= %s AND fecha_hora < %s + INTERVAL 1 DAY"

    ventas = db.query_one(
        f"""SELECT COUNT(*) AS cantidad, COALESCE(SUM(monto_total), 0) AS monto,
                   COALESCE(SUM(costo_total), 0) AS costo
            FROM ventas WHERE empresa_id = %s AND estado = 'CONFIRMADA' AND {periodo}""",
        rango,
    )
    unidades_vendidas = db.query_one(
        f"""SELECT COALESCE(SUM(d.cantidad), 0) AS u FROM detalle_ventas d JOIN ventas v ON v.id = d.venta_id
            WHERE v.empresa_id = %s AND v.estado = 'CONFIRMADA' AND v.{periodo}""",
        rango,
    )["u"]
    anuladas = db.query_one(
        f"SELECT COUNT(*) AS n, COALESCE(SUM(monto), 0) AS monto FROM notas_credito WHERE empresa_id = %s AND {periodo}",
        rango,
    )
    perdidas = db.query_one(
        f"""SELECT COALESCE(SUM(cantidad), 0) AS unidades, COALESCE(SUM(costo_total), 0) AS costo
            FROM perdidas WHERE empresa_id = %s AND {periodo}""",
        rango,
    )
    ingresos = db.query_one(
        """SELECT COALESCE(SUM(cantidad_ingresada), 0) AS unidades,
                  COALESCE(SUM(inversion_total), 0) AS inversion
           FROM lotes WHERE empresa_id = %s AND fecha_ingreso >= %s AND fecha_ingreso < %s + INTERVAL 1 DAY""",
        rango,
    )
    # %PPI: último conteo físico de cada producto dentro del período.
    ppi = db.query_one(
        """SELECT COALESCE(SUM(c.stock_fisico), 0) AS fisico, COALESCE(SUM(c.stock_sistema), 0) AS sistema,
                  COUNT(*) AS productos
           FROM conteos_inventario c
           JOIN (SELECT producto_id, MAX(id) AS id FROM conteos_inventario
                 WHERE empresa_id = %s AND fecha_hora >= %s AND fecha_hora < %s + INTERVAL 1 DAY
                 GROUP BY producto_id) ult ON ult.id = c.id""",
        rango,
    )
    stock = db.query_one(
        """SELECT COALESCE(SUM(stock_bodega), 0) AS bodega, COALESCE(SUM(stock_tienda), 0) AS tienda,
                  COALESCE(SUM(CASE WHEN stock_bodega + stock_tienda <= stock_critico THEN 1 ELSE 0 END), 0) AS criticos
           FROM inventario WHERE empresa_id = %s""",
        (empresa_id,),
    )
    valor_inventario = db.query_one(
        "SELECT COALESCE(SUM(cantidad_disponible * costo_unitario), 0) AS v FROM lotes WHERE empresa_id = %s",
        (empresa_id,),
    )["v"]

    ventas_por_producto = db.query(
        f"""SELECT p.codigo_sku, p.nombre,
                   COALESCE(SUM(CASE WHEN v.id IS NOT NULL THEN d.cantidad END), 0) AS unidades,
                   COALESCE(SUM(CASE WHEN v.id IS NOT NULL THEN d.subtotal END), 0) AS monto
            FROM productos p
            LEFT JOIN detalle_ventas d ON d.producto_id = p.id
            LEFT JOIN ventas v ON v.id = d.venta_id AND v.estado = 'CONFIRMADA' AND v.{periodo}
            WHERE p.empresa_id = %s AND p.activo = 1
            GROUP BY p.id, p.codigo_sku, p.nombre""",
        (desde, hasta, empresa_id),
    )
    mas_vendidos = sorted(ventas_por_producto, key=lambda f: (-f["unidades"], f["nombre"]))[:5]
    menos_vendidos = sorted(ventas_por_producto, key=lambda f: (f["unidades"], f["nombre"]))[:5]

    por_vendedor = db.query(
        f"""SELECT CONCAT(t.nombre, ' ', t.apellido) AS vendedor, COUNT(v.id) AS ventas,
                   COALESCE(SUM(v.monto_total), 0) AS monto
            FROM ventas v JOIN trabajadores t ON t.id = v.trabajador_id
            WHERE v.empresa_id = %s AND v.estado = 'CONFIRMADA' AND v.{periodo}
            GROUP BY t.id, t.nombre, t.apellido ORDER BY monto DESC""",
        rango,
    )
    por_dia = db.query(
        f"""SELECT DATE(fecha_hora) AS dia, COUNT(*) AS ventas, SUM(monto_total) AS monto, SUM(costo_total) AS costo
            FROM ventas WHERE empresa_id = %s AND estado = 'CONFIRMADA' AND {periodo}
            GROUP BY DATE(fecha_hora) ORDER BY dia""",
        rango,
    )
    por_categoria = db.query(
        f"""SELECT c.nombre AS categoria, SUM(d.cantidad) AS unidades, SUM(d.subtotal) AS monto
            FROM detalle_ventas d JOIN ventas v ON v.id = d.venta_id
            JOIN productos p ON p.id = d.producto_id JOIN categorias c ON c.id = p.categoria_id
            WHERE v.empresa_id = %s AND v.estado = 'CONFIRMADA' AND v.{periodo}
            GROUP BY c.id, c.nombre ORDER BY monto DESC""",
        rango,
    )
    perdidas_por_motivo = db.query(
        f"""SELECT motivo, SUM(cantidad) AS unidades, SUM(costo_total) AS costo
            FROM perdidas WHERE empresa_id = %s AND {periodo} GROUP BY motivo ORDER BY costo DESC""",
        rango,
    )

    monto = Decimal(ventas["monto"])
    costo = Decimal(ventas["costo"])
    ganancia_bruta = monto - costo
    return {
        "ventas": ventas,
        "unidades_vendidas": unidades_vendidas,
        "anuladas": anuladas,
        "perdidas": perdidas,
        "ingresos": ingresos,
        "stock": stock,
        "valor_inventario": valor_inventario,
        "ganancia_bruta": ganancia_bruta,
        "ganancia_neta": ganancia_bruta - Decimal(perdidas["costo"]),
        "ticket_promedio": (monto / ventas["cantidad"]) if ventas["cantidad"] else 0,
        "ppi": _pct(ppi["fisico"], ppi["sistema"]),
        "ppi_productos": ppi["productos"],
        "pmr": _pct(perdidas["unidades"], ingresos["unidades"]),
        "mbo": _pct(ganancia_bruta, monto),
        "metas": METAS,
        "mas_vendidos": mas_vendidos,
        "menos_vendidos": menos_vendidos,
        "por_vendedor": por_vendedor,
        "por_dia": por_dia,
        "perdidas_por_motivo": perdidas_por_motivo,
        "por_categoria": por_categoria,
    }


# ---------------------------------------------------------------------------
# Gráfico de torta interactivo del dashboard
# ---------------------------------------------------------------------------
MESES = ("Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre",
         "Noviembre", "Diciembre")
MAX_PORCIONES = 8


def _ultimos_meses(hasta: str, cantidad: int = 12) -> list[tuple[int, int]]:
    """Lista de (año, mes) de los últimos `cantidad` meses que terminan en el mes de `hasta`."""
    anio, mes = int(hasta[:4]), int(hasta[5:7])
    lista = []
    for _ in range(cantidad):
        lista.append((anio, mes))
        anio, mes = (anio - 1, 12) if mes == 1 else (anio, mes - 1)
    return lista[::-1]


def _por_mes(sql: str, empresa_id: int, hasta: str) -> tuple[list[str], list[float]]:
    """Agrupa por mes los últimos 12 meses (solo los meses con movimiento)."""
    meses = _ultimos_meses(hasta)
    desde = f"{meses[0][0]:04d}-{meses[0][1]:02d}-01"
    filas = {(f["anio"], f["mes"]): float(f["valor"]) for f in db.query(sql, (empresa_id, desde, hasta))}
    etiquetas, valores = [], []
    for anio, mes in meses:
        if filas.get((anio, mes)):
            etiquetas.append(f"{MESES[mes - 1]} {anio}")
            valores.append(filas[(anio, mes)])
    return etiquetas, valores


def _recortar(filas: list[dict[str, Any]], etiqueta: str, valor: str) -> tuple[list[str], list[float]]:
    """Deja las porciones más grandes y suma el resto en "Otros" para que la torta se lea bien."""
    etiquetas = [str(f[etiqueta]) for f in filas[:MAX_PORCIONES]]
    valores = [float(f[valor]) for f in filas[:MAX_PORCIONES]]
    resto = sum(float(f[valor]) for f in filas[MAX_PORCIONES:])
    if resto:
        etiquetas.append("Otros")
        valores.append(resto)
    return etiquetas, valores


def tortas(empresa_id: int, desde: str, hasta: str) -> dict[str, dict[str, Any]]:
    """Datos de cada vista del gráfico de torta. Los meses miran 12 meses hacia atrás; el resto, el período elegido."""
    periodo = "fecha_hora >= %s AND fecha_hora < %s + INTERVAL 1 DAY"
    meses_v = _por_mes(
        f"""SELECT YEAR(fecha_hora) AS anio, MONTH(fecha_hora) AS mes, SUM(monto_total) AS valor
            FROM ventas WHERE empresa_id = %s AND estado = 'CONFIRMADA' AND {periodo} GROUP BY anio, mes""",
        empresa_id, hasta)
    meses_m = _por_mes(
        f"""SELECT YEAR(fecha_hora) AS anio, MONTH(fecha_hora) AS mes, SUM(costo_total) AS valor
            FROM perdidas WHERE empresa_id = %s AND {periodo} GROUP BY anio, mes""",
        empresa_id, hasta)
    rango = (empresa_id, desde, hasta)
    productos = _recortar(db.query(
        f"""SELECT CONCAT(p.nombre, ' · ', m.nombre) AS etiqueta, SUM(d.cantidad) AS valor
            FROM detalle_ventas d JOIN ventas v ON v.id = d.venta_id JOIN productos p ON p.id = d.producto_id
            JOIN marcas m ON m.id = p.marca_id
            WHERE v.empresa_id = %s AND v.estado = 'CONFIRMADA' AND v.{periodo}
            GROUP BY p.id, p.nombre, m.nombre ORDER BY valor DESC, p.nombre""", rango), "etiqueta", "valor")
    vendedores = _recortar(db.query(
        f"""SELECT CONCAT(t.nombre, ' ', t.apellido) AS etiqueta, COUNT(*) AS valor
            FROM ventas v JOIN trabajadores t ON t.id = v.trabajador_id
            WHERE v.empresa_id = %s AND v.estado = 'CONFIRMADA' AND v.{periodo}
            GROUP BY t.id, t.nombre, t.apellido ORDER BY valor DESC, etiqueta""", rango), "etiqueta", "valor")
    semanas = db.query(
        f"""SELECT FLOOR((DAY(fecha_hora) - 1) / 7) + 1 AS semana, SUM(monto_total) AS valor
            FROM ventas WHERE empresa_id = %s AND estado = 'CONFIRMADA' AND {periodo}
            GROUP BY semana ORDER BY semana""", rango)
    dias = {1: "1 al 7", 2: "8 al 14", 3: "15 al 21", 4: "22 al 28", 5: "29 al 31"}
    categorias = _recortar(db.query(
        f"""SELECT c.nombre AS etiqueta, SUM(d.subtotal) AS valor
            FROM detalle_ventas d JOIN ventas v ON v.id = d.venta_id JOIN productos p ON p.id = d.producto_id
            JOIN categorias c ON c.id = p.categoria_id
            WHERE v.empresa_id = %s AND v.estado = 'CONFIRMADA' AND v.{periodo}
            GROUP BY c.id, c.nombre ORDER BY valor DESC""", rango), "etiqueta", "valor")

    def vista(titulo: str, destacado: str, formato: str, datos: tuple[list[str], list[float]], nota: str) -> dict[str, Any]:
        return {"titulo": titulo, "destacado": destacado, "formato": formato,
                "etiquetas": datos[0], "valores": datos[1], "nota": nota}

    return {
        "meses": vista("Ventas por mes", "Mejor mes", "pesos", meses_v, "Últimos 12 meses hasta la fecha «hasta»."),
        "mermas": vista("Pérdidas por merma por mes", "Mes con más pérdida", "pesos", meses_m,
                        "Costo de lo dado de baja, últimos 12 meses."),
        "productos": vista("Productos más vendidos", "Producto más vendido", "unidades", productos,
                           "Unidades vendidas en el período."),
        "vendedores": vista("Boletas por vendedor", "Vendedor con más ventas", "ventas", vendedores,
                            "Cantidad de ventas confirmadas en el período."),
        "semanas": vista("Ventas por semana del mes", "Mejor semana", "pesos",
                         ([f"Semana {int(f['semana'])} (días {dias[int(f['semana'])]})" for f in semanas],
                          [float(f["valor"]) for f in semanas]),
                         "Suma de cada semana del mes dentro del período."),
        "categorias": vista("Ventas por categoría", "Categoría que más vende", "pesos", categorias,
                            "Monto vendido en el período."),
    }
