"""Carga la tienda MatyTech con 3 meses de operación simulada (agosto a noviembre de 2026).

Todo pasa por la lógica real del sistema (rutas, servicios, FEFO/FIFO, folios, triggers y auditoría):
el script "viaja en el tiempo" fijando la hora de MySQL (SET TIMESTAMP) y la de Python en cada operación.

Uso:  python init_db.py --reset   y luego   python seed_matytech.py

Credenciales (contraseña de todos: maty1998):
    Administrador : RUT 19.957.580-5  (o admin@matytech.cl)
    Bodegueros    : 17.345.212-6, 18.902.441-K
    Vendedores    : 19.234.567-?, ... (se listan al terminar)
"""
from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta

from app import create_app, db
from app.utils.rut import calcular_dv

PASSWORD = "maty1998"
INICIO = datetime(2026, 8, 13, 9, 0)
FIN = date(2026, 11, 12)
random.seed(1998)

# ---------------------------------------------------------------------------
# Reloj simulado: MySQL (NOW, CURRENT_TIMESTAMP) y Python (fecha de la venta y garantía)
# ---------------------------------------------------------------------------
RELOJ = {"ahora": INICIO}


class _Reloj(datetime):
    @classmethod
    def now(cls, tz=None):  # noqa: D401
        return RELOJ["ahora"]


def rut(cuerpo: int) -> str:
    texto = str(cuerpo)
    return f"{texto}-{calcular_dv(texto)}"


# (sku, nombre, categoría, marca, garantía meses, cajas iniciales, unidades por caja, costo, precio, popularidad)
PRODUCTOS = [
    ("7806501000011", "Notebook IdeaPad 3 15\" Ryzen 5 8GB/512GB", "Tecnología", "Lenovo", 12, 1, 4, 380000, 549990, 1.2),
    ("7806501000028", "Notebook 14\" Intel Core i3 8GB/256GB", "Tecnología", "HP", 12, 1, 4, 320000, 459990, 1.2),
    ("7806501000035", "Notebook TUF Gaming F15 RTX 3050", "Tecnología", "ASUS", 12, 1, 3, 650000, 899990, 0.6),
    ("7806501000042", "Tablet Galaxy Tab A9 64GB", "Tecnología", "Samsung", 12, 1, 6, 110000, 169990, 1.5),
    ("7806501000059", "iPad 10.ª generación 64GB", "Tecnología", "Apple", 12, 1, 4, 330000, 449990, 0.8),
    ("7806501000066", "Celular Galaxy A35 128GB", "Tecnología", "Samsung", 12, 2, 5, 230000, 329990, 2.5),
    ("7806501000073", "Celular Redmi Note 13 256GB", "Tecnología", "Xiaomi", 12, 2, 5, 150000, 219990, 3.0),
    ("7806501000080", "iPhone 15 128GB", "Tecnología", "Apple", 12, 1, 5, 680000, 899990, 0.9),
    ("7806501000097", "Smartband Mi Band 8", "Tecnología", "Xiaomi", 12, 2, 10, 22000, 39990, 3.5),
    ("7806501000103", "Smartwatch Galaxy Watch6 40mm", "Tecnología", "Samsung", 12, 1, 5, 160000, 249990, 1.0),
    ("7806501000110", "Mouse inalámbrico M170", "Tecnología", "Logitech", 12, 4, 10, 6500, 12990, 9.0),
    ("7806501000127", "Mouse gamer G203 Lightsync", "Tecnología", "Logitech", 12, 2, 10, 17000, 29990, 5.0),
    ("7806501000134", "Teclado mecánico Kumara K552", "Tecnología", "Redragon", 12, 2, 8, 24000, 39990, 3.5),
    ("7806501000141", "Combo teclado y mouse MK235", "Tecnología", "Logitech", 12, 2, 10, 15000, 24990, 4.0),
    ("7806501000158", "Audífonos Tune 520BT", "Tecnología", "JBL", 12, 3, 8, 28000, 44990, 6.0),
    ("7806501000165", "Audífonos WH-CH720N cancelación de ruido", "Tecnología", "Sony", 12, 1, 6, 65000, 99990, 2.0),
    ("7806501000172", "Audífonos gamer Cloud Stinger 2", "Tecnología", "HyperX", 12, 2, 6, 30000, 49990, 3.0),
    ("7806501000189", "Parlante bluetooth Flip 6", "Electrónica", "JBL", 12, 1, 6, 75000, 119990, 2.0),
    ("7806501000196", "Parlante bluetooth Go 3", "Electrónica", "JBL", 12, 2, 10, 20000, 34990, 5.0),
    ("7806501000202", "Webcam C920 Full HD", "Tecnología", "Logitech", 12, 1, 6, 45000, 69990, 1.5),
    ("7806501000219", "Monitor 24\" Full HD IPS", "Tecnología", "Samsung", 12, 1, 5, 85000, 129990, 2.0),
    ("7806501000226", "Monitor UltraGear 27\" 144 Hz", "Tecnología", "LG", 12, 1, 4, 180000, 269990, 1.0),
    ("7806501000233", "Pendrive DataTraveler 64GB", "Tecnología", "Kingston", 12, 4, 20, 4000, 8990, 10.0),
    ("7806501000240", "SSD A400 480GB", "Tecnología", "Kingston", 12, 2, 10, 24000, 39990, 3.5),
    ("7806501000257", "Disco externo Expansion 1TB", "Tecnología", "Seagate", 12, 1, 8, 42000, 64990, 2.0),
    ("7806501000264", "Tarjeta microSD Ultra 128GB", "Tecnología", "SanDisk", 12, 3, 20, 8000, 15990, 7.0),
    ("7806501000271", "Router WiFi Archer C6 AC1200", "Tecnología", "TP-Link", 12, 1, 8, 25000, 39990, 2.0),
    ("7806501000288", "Impresora multifuncional Smart Tank 580", "Tecnología", "HP", 12, 1, 3, 120000, 179990, 0.8),
    ("7806501000295", "Consola PlayStation 5 Slim", "Electrónica", "Sony", 12, 1, 3, 420000, 589990, 1.0),
    ("7806501000301", "Consola Switch OLED", "Electrónica", "Nintendo", 12, 1, 4, 290000, 389990, 1.0),
    ("7806501000318", "Control inalámbrico DualSense", "Electrónica", "Sony", 12, 2, 6, 45000, 69990, 2.5),
    ("7806501000325", "Cable USB-C a USB-C 1 m", "Otros", "Anker", 0, 5, 20, 3500, 7990, 12.0),
    ("7806501000332", "Cargador rápido USB-C 25W", "Electrónica", "Samsung", 6, 4, 10, 9000, 16990, 9.0),
    ("7806501000349", "Power bank 10.000 mAh", "Electrónica", "Xiaomi", 6, 2, 10, 14000, 24990, 6.0),
    ("7806501000356", "Funda silicona para celular", "Otros", "Genérica", 0, 5, 25, 1500, 4990, 11.0),
    ("7806501000363", "Lámina de vidrio templado", "Otros", "Genérica", 0, 6, 25, 800, 3990, 13.0),
    ("7806501000370", "Pilas alcalinas AA x4", "Otros", "Duracell", 0, 4, 24, 2200, 4490, 8.0),
    ("7806501000387", "Smart TV 55\" 4K UHD Crystal", "Televisores", "Samsung", 24, 1, 3, 330000, 479990, 0.9),
    ("7806501000394", "Smart TV 43\" Full HD webOS", "Televisores", "LG", 24, 1, 3, 210000, 299990, 1.0),
    ("7806501000400", "Smart TV 65\" 4K Google TV", "Televisores", "TCL", 24, 1, 2, 390000, 549990, 0.5),
    ("7806501000417", "Aspiradora robot Vacuum E10", "Electrodomésticos", "Xiaomi", 12, 1, 3, 150000, 229990, 0.6),
    ("7806501000424", "Silla gamer Explore", "Mueblería", "Cougar", 6, 1, 4, 110000, 169990, 0.8),
    ("7806501000431", "Escritorio gamer 120 cm", "Mueblería", "Cougar", 6, 1, 3, 75000, 119990, 0.5),
]
SKUS = [p[0] for p in PRODUCTOS]
PESO = {p[0]: p[9] for p in PRODUCTOS}
INFO = {p[0]: p for p in PRODUCTOS}
ITEMS_DIA = 34.0  # unidades vendidas promedio por día (se usa para reponer)
DEMANDA = {s: ITEMS_DIA * PESO[s] / sum(PESO.values()) for s in SKUS}

BODEGUEROS = [(17345212, "Felipe", "Rojas"), (18902441, "Javiera", "Contreras")]
VENDEDORES = [(19234567, "Camila", "Pérez"), (20114558, "Diego", "Fuentes"),
              (18456901, "Valentina", "Soto"), (19876002, "Benjamín", "Castro")]
VENDEDOR_TARDE = (20567333, "Sebastián", "Muñoz")       # entra el 15-09
BAJA = (20114558, date(2026, 10, 20))                   # Diego deja la empresa
PENDIENTE = (21003456, "Ignacio", "Morales")            # solicitud sin aprobar al final
MOTIVOS_R = {}
CLIENTES_FACTURA = [
    ("76.543.210-3", "Servicios Informáticos Andes SpA", "Servicios informáticos", "Av. Apoquindo 4501, Las Condes"),
    ("77.120.350-7", "Constructora Los Robles Ltda.", "Construcción", "Los Robles 220, Maipú"),
    ("76.889.012-9", "Colegio San Marcos", "Educación", "San Marcos 1450, Ñuñoa"),
    ("77.654.987-8", "Clínica Dental Sonrisa SpA", "Servicios de salud", "Irarrázaval 3010, Ñuñoa"),
]
MOTIVOS_NC = ["Cliente devolvió el producto sellado dentro de plazo", "Producto con falla de fábrica, se cambia por otro",
              "Error en el producto cobrado", "Cliente desistió de la compra"]


def main() -> None:
    app = create_app()
    app.config["WTF_CSRF_ENABLED"] = False

    @app.before_request
    def _hora_simulada():
        db.get_db().cursor().execute("SET TIMESTAMP = %s", (RELOJ["ahora"].timestamp(),))

    import app.services.ventas as servicio_ventas
    servicio_ventas.datetime = _Reloj

    with app.app_context():
        if db.query_one("SELECT id FROM empresas WHERE rut = '19957580-5'"):
            print("MatyTech ya existe. Usa 'python init_db.py --reset' para empezar de cero.")
            return

    def en(momento: datetime) -> None:
        RELOJ["ahora"] = momento

    def q(sql, params=()):
        with app.app_context():
            return db.query(sql, params)

    # --- Registro de la tienda y de los trabajadores ------------------------------------------------
    admin = app.test_client()
    admin.post("/registro/empleador", data=dict(
        nombre_fantasia="MatyTech", razon_social="Matías Anjari Brieba", rut="19.957.580-5",
        nombre="Matías", apellido="Anjari", email="admin@matytech.cl", password=PASSWORD, password2=PASSWORD,
        pregunta_1="MASCOTA", respuesta_1="Max", pregunta_2="COLOR", respuesta_2="Morado"))
    admin.post("/login", data=dict(identificador="19957580-5", password=PASSWORD))
    admin.post("/admin/configuracion", data=dict(razon_social="Matías Anjari Brieba", nombre_fantasia="MatyTech",
                                                 direccion="Av. Libertador Bernardo O'Higgins 3470, Estación Central",
                                                 telefono="+56 9 5555 1998"))

    def contratar(cuerpo, nombre, apellido, rol):
        app.test_client().post("/registro/trabajador", data=dict(
            nombre_empresa="MatyTech", rut_empresa="19.957.580-5", nombre=nombre, apellido=apellido,
            rut=rut(cuerpo), rol=rol, password=PASSWORD, password2=PASSWORD))
        fila = q("SELECT usuario_id FROM trabajadores WHERE rut = %s", (rut(cuerpo),))[0]
        admin.post(f"/admin/trabajadores/{fila['usuario_id']}/estado/aprobar")

    en(INICIO + timedelta(minutes=20))
    for cuerpo, nombre, apellido in BODEGUEROS:
        contratar(cuerpo, nombre, apellido, "BODEGUERO")
    for cuerpo, nombre, apellido in VENDEDORES:
        contratar(cuerpo, nombre, apellido, "VENDEDOR")

    def sesion(cuerpo):
        cliente = app.test_client()
        cliente.post("/login", data=dict(identificador=rut(cuerpo), password=PASSWORD))
        return cliente

    bodegueros = [sesion(b[0]) for b in BODEGUEROS]
    vendedores = {v[0]: sesion(v[0]) for v in VENDEDORES}
    categorias = {c["nombre"]: c["id"] for c in q("SELECT id, nombre FROM categorias")}
    costo_actual = {s: INFO[s][7] for s in SKUS}

    def stock(sku):
        return q("""SELECT i.stock_bodega AS b, i.stock_tienda AS t FROM inventario i
                    JOIN productos p ON p.id = i.producto_id WHERE p.codigo_sku = %s""", (sku,))[0]

    def ingresar(sku, cajas, momento, inicial=False):
        en(momento)
        _, nombre, cat, marca, garantia, _c, por_caja, _costo, precio, _p = INFO[sku]
        datos = dict(codigo_sku=sku, numero_lote=f"L-{momento:%y%m%d}-{sku[-4:]}", cantidad_bultos=cajas,
                     unidades_por_bulto=por_caja, modo_costo="UNITARIO", costo=round(costo_actual[sku]), precio_venta=precio)
        if inicial:
            datos.update(nombre=nombre, categoria_id=categorias[cat], marca=marca, meses_garantia=garantia or "",
                         stock_critico=max(2, round(DEMANDA[sku] * 4)))
        random.choice(bodegueros).post("/bodega/lotes", data=datos)

    def transferir(sku, cantidad, momento):
        en(momento)
        random.choice(bodegueros).post("/bodega/transferencias", data=dict(codigo_sku=sku, cantidad=cantidad))

    # --- Stock inicial ------------------------------------------------------------------------------
    for i, sku in enumerate(SKUS):
        ingresar(sku, max(INFO[sku][5], round(DEMANDA[sku] * 21 / INFO[sku][6] + 0.5)), INICIO + timedelta(minutes=40 + i), True)
    for i, sku in enumerate(SKUS):
        s = stock(sku)
        transferir(sku, max(1, min(s["b"], round(DEMANDA[sku] * 6 + 1))), INICIO + timedelta(hours=1, minutes=30 + i))

    # --- Operación diaria ---------------------------------------------------------------------------
    contadores = {"ventas": 0, "rechazadas": 0, "facturas": 0, "lotes": len(SKUS), "transferencias": len(SKUS),
                  "mermas": 0, "conteos": 0, "notas": 0}
    dia = INICIO.date() + timedelta(days=1)
    total_dias = (FIN - INICIO.date()).days
    while dia <= FIN:
        avance = (dia - INICIO.date()).days / total_dias
        manana = datetime.combine(dia, datetime.min.time())
        # Personal del día
        if dia == date(2026, 9, 15):
            en(manana + timedelta(hours=9))
            contratar(*VENDEDOR_TARDE, "VENDEDOR")
            vendedores[VENDEDOR_TARDE[0]] = sesion(VENDEDOR_TARDE[0])
        if dia == BAJA[1]:
            en(manana + timedelta(hours=9, minutes=5))
            usuario = q("SELECT usuario_id FROM trabajadores WHERE rut = %s", (rut(BAJA[0]),))[0]["usuario_id"]
            admin.post(f"/admin/trabajadores/{usuario}/estado/baja")
            vendedores.pop(BAJA[0])
        # Los costos de los proveedores suben de a poco (se nota en el costo FIFO)
        if dia.day == 1:
            for sku in SKUS:
                costo_actual[sku] *= random.uniform(1.0, 1.04)
        # Reposición lunes y jueves
        if dia.weekday() in (0, 3):
            minuto = 0
            for sku in SKUS:
                s = stock(sku)
                if s["b"] + s["t"] < DEMANDA[sku] * 12:
                    cajas = max(1, round(DEMANDA[sku] * 20 / INFO[sku][6] + 0.5))
                    ingresar(sku, cajas, manana + timedelta(hours=9, minutes=minuto))
                    contadores["lotes"] += 1
                    minuto += 2
        # Reposición de la tienda cada mañana
        minuto = 0
        for sku in SKUS:
            s = stock(sku)
            objetivo = max(2, round(DEMANDA[sku] * 5 + 1))
            if s["t"] < objetivo / 2 and s["b"] > 0:
                transferir(sku, min(s["b"], objetivo - s["t"]), manana + timedelta(hours=9, minutes=40 + minuto))
                contadores["transferencias"] += 1
                minuto += 1
        # Ventas del día: más los viernes y sábados, y con crecimiento en el período
        factor = {4: 1.35, 5: 1.6, 6: 0.8}.get(dia.weekday(), 1.0) * (0.85 + 0.35 * avance)
        if dia.month == 11 and dia.day >= 10:
            factor *= 1.15
        n_ventas = max(4, round(random.gauss(17 * factor, 3)))
        horas = sorted(random.uniform(10, 20.5) for _ in range(n_ventas))
        activos = list(vendedores.items())
        hoy_ventas = []
        for h in horas:
            en(manana + timedelta(hours=h))
            k = random.choices([1, 1, 1, 2, 2, 3], k=1)[0]
            elegidos = set()
            while len(elegidos) < k:
                elegidos.add(random.choices(SKUS, weights=[PESO[s] for s in SKUS], k=1)[0])
            items = [{"sku": s, "cantidad": (random.choice([1, 1, 1, 2, 3]) if INFO[s][8] < 20000 else 1)} for s in elegidos]
            factura = random.random() < 0.08
            datos = {"items": json.dumps(items),
                     "medio_pago": random.choices(["DEBITO", "EFECTIVO", "PAYPAL"], [52, 36, 12])[0],
                     "tipo_documento": "FACTURA" if factura else "BOLETA",
                     "descuento": random.choice(["0"] * 12 + ["1000", "2000", "5000"])}
            if factura:
                c = random.choice(CLIENTES_FACTURA)
                datos.update(cliente_rut=c[0], cliente_razon_social=c[1], cliente_giro=c[2], cliente_direccion=c[3])
            _rut, cliente = random.choice(activos)
            if datos["medio_pago"] == "PAYPAL":
                # Flujo real de la pasarela simulada: orden -> el cliente aprueba -> la venta captura el pago.
                orden = cliente.post("/ventas/api/paypal/orden", data={"items": datos["items"], "descuento": datos["descuento"]})
                if orden.status_code == 201:
                    orden_id = orden.get_json()["orden_id"]
                    app.test_client().post(f"/paypal-sandbox/checkoutnow?token={orden_id}", data={
                        "email": random.choice(["comprador@sandbox.contabox.cl", "cliente.demo@sandbox.contabox.cl"]),
                        "password": "sandbox123", "accion": "pagar"})
                    datos["paypal_orden"] = orden_id
                    contadores["paypal"] = contadores.get("paypal", 0) + 1
            r = cliente.post("/ventas/api/confirmar", data=datos)
            if r.status_code == 200:
                contadores["ventas"] += 1
                contadores["facturas"] += factura
                hoy_ventas.append((r.get_json(), h))
            else:
                contadores["rechazadas"] += 1
                MOTIVOS_R[(factura, r.get_json().get("error") if r.is_json else r.status_code)] = MOTIVOS_R.get((factura, r.get_json().get("error") if r.is_json else r.status_code), 0) + 1
        # Mermas ocasionales
        if random.random() < 0.32:
            en(manana + timedelta(hours=random.uniform(12, 18)))
            sku = random.choices(SKUS, weights=[PESO[s] for s in SKUS], k=1)[0]
            motivo = random.choices(["DETERIORO_FISICO", "ROBO_HURTO", "OTRO"], [60, 25, 15])[0]
            obs = {"DETERIORO_FISICO": random.choice(["Caja dañada en el traslado", "Producto golpeado en exhibición",
                                                      "Pantalla trizada al desembalar", ""]),
                   "ROBO_HURTO": random.choice(["Faltante detectado en góndola", "Hurto captado por cámara", ""]),
                   "OTRO": random.choice(["Unidad de exhibición inutilizable", "Producto usado como demostración"])}[motivo]
            s = stock(sku)
            origen = "TIENDA" if s["t"] > 0 else "BODEGA"
            if s[origen[0].lower()] > 0:
                random.choice(bodegueros).post("/bodega/mermas", data=dict(
                    codigo_sku=sku, cantidad=1 if INFO[sku][8] > 20000 else random.randint(1, 3), origen=origen,
                    motivo=motivo, observacion=obs))
                contadores["mermas"] += 1
        # Notas de crédito ocasionales (las emite el administrador)
        if hoy_ventas and random.random() < 0.09:
            venta, h = random.choice(hoy_ventas)
            en(manana + timedelta(hours=min(20.9, h + random.uniform(0.2, 0.8))))
            venta_id = int(venta["url_boleta"].split("/")[2].split("?")[0])
            admin.post(f"/ventas/{venta_id}/nota-credito", data=dict(motivo=random.choice(MOTIVOS_NC)))
            contadores["notas"] += 1
        # Conteo físico: último día de cada mes y el 10-11
        if (dia + timedelta(days=1)).day == 1 or dia == date(2026, 11, 10):
            en(manana + timedelta(hours=21))
            for sku in random.sample(SKUS, 14):
                s = stock(sku)
                fisico = s["b"] + s["t"] - (random.choice([1, 1, 2]) if random.random() < 0.2 and s["b"] + s["t"] > 2 else 0)
                random.choice(bodegueros).post("/bodega/conteos", data=dict(codigo_sku=sku, stock_fisico=fisico))
                contadores["conteos"] += 1
        dia += timedelta(days=1)

    # --- Cierre: solicitud pendiente y suscripción activa por un año --------------------------------
    en(datetime(2026, 11, 12, 18, 30))
    app.test_client().post("/registro/trabajador", data=dict(
        nombre_empresa="MatyTech", rut_empresa="19.957.580-5", nombre=PENDIENTE[1], apellido=PENDIENTE[2],
        rut=rut(PENDIENTE[0]), rol="VENDEDOR", password=PASSWORD, password2=PASSWORD))
    with app.app_context():
        with db.transaccion() as cur:
            cur.execute("UPDATE empresas SET suscripcion_hasta = '2027-11-12 23:59:59' WHERE rut = '19957580-5'")

    print("MatyTech cargada (13-08-2026 al 12-11-2026):")
    for clave, valor in contadores.items():
        print(f"  {clave}: {valor}")
    print(f"Administrador: RUT 19.957.580-5 o admin@matytech.cl / {PASSWORD}")
    print("Bodegueros: " + ", ".join(rut(b[0]) for b in BODEGUEROS))
    print("Vendedores: " + ", ".join(rut(v[0]) for v in VENDEDORES + [VENDEDOR_TARDE]) + f" (de baja: {rut(BAJA[0])})")
    print(f"Contraseña de todos: {PASSWORD}")


if __name__ == "__main__":
    main()
