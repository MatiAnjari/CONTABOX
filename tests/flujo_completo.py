"""Flujo completo de extremo a extremo de ContaBox (integración: rutas + servicios + MySQL).

Recorre los casos de uso reales con el cliente de pruebas de Flask y verifica el efecto en la base.
Cada verificación queda registrada en RESULTADOS como (descripción, aprobada).
Se ejecuta desde pytest (tests/test_integracion.py) sobre la base contabox_pruebas.
"""
import io, json, sys, threading, re
from app import create_app, db
app = create_app(); app.config["WTF_CSRF_ENABLED"] = False
RESULTADOS = []
FALLAS = []
def chk(cond, msg):
    RESULTADOS.append((msg, bool(cond)))
    if not cond: FALLAS.append(msg)
PNG = b"\x89PNG\r\n\x1a\n" + b"0"*100
def png(n="c.png"): return (io.BytesIO(PNG), n)
def q(sql, p=()):
    with app.app_context(): return db.query(sql, p)

# --- registro empresa A
a = app.test_client()
r = a.post("/registro/empleador", data=dict(nombre_fantasia="Almacén Don Pepe", razon_social="Comercial Pepe SpA", rut="76.123.456-0", nombre="José", apellido="Pérez", email="pepe@x.cl", password="clave1234", password2="clave1234", pregunta_1="MASCOTA", respuesta_1="Toby", pregunta_2="CIUDAD", respuesta_2="Valparaíso"), follow_redirects=True)
chk("Mes gratis" in r.text and "Dashboard" in r.text, "registro admin -> dashboard")
r = app.test_client().post("/registro/empleador", data=dict(nombre_fantasia="X", rut="76123456-0", nombre="a", apellido="b", email="o@x.cl", password="abcdefgh", password2="abcdefgh"))
chk("letras y números" in r.text and "Ya existe una empresa" in r.text or "letras y n" in r.text, "password débil / rut duplicado")
h = q("SELECT password_hash FROM usuarios WHERE email='pepe@x.cl'")[0]["password_hash"]
chk(h.startswith("$2b$12$"), "hash bcrypt")

# --- solicitud vendedor y aprobación
v = app.test_client()
r = v.post("/registro/trabajador", data=dict(nombre_empresa="almacén don pepe", rut_empresa="76123456-0", nombre="Ana", apellido="Soto", rut="12.345.678-5", rol="VENDEDOR", password="clave1234", password2="clave1234"), follow_redirects=True)
chk("Solicitud enviada" in r.text, "solicitud vendedor")
r = v.post("/login", data=dict(identificador="12345678-5", password="clave1234")); chk("aún no ha sido aprobada" in r.text, "pendiente bloqueado")
ana = q("SELECT usuario_id FROM trabajadores WHERE rut='12345678-5'")[0]["usuario_id"]
r = a.post(f"/admin/trabajadores/{ana}/estado/aprobar", follow_redirects=True); chk("aprobada" in r.text, "aprobar vendedor")
r = v.post("/login", data=dict(identificador="12.345.678-5", password="clave1234")); chk(r.location.endswith("/ventas/"), "vendedor -> POS")

# --- admin crea bodeguero con credencial temporal
r = a.post("/admin/trabajadores/nuevo", data=dict(nombre="Luis", apellido="Rojas", rut="11111111-1", rol="BODEGUERO"))
tmp = re.search(r'<code class="fs-5">(\w+)</code>', r.text); chk(tmp is not None, "credencial temporal mostrada")
b = app.test_client()
r = b.post("/login", data=dict(identificador="11111111-1", password=tmp.group(1)), follow_redirects=True)
chk("credencial temporal" in r.text, "fuerza cambio de contraseña")
chk(b.get("/bodega/").status_code == 302, "bloqueado hasta cambiar")
r = b.post("/cambiar-password", data=dict(actual=tmp.group(1), nueva="bodega123", nueva2="bodega123"), follow_redirects=True)
chk("Existencias" in r.text, "cambio ok -> bodega")

# --- RBAC
chk(v.get("/bodega/").status_code == 403, "vendedor 403 bodega")
chk(v.get("/admin/").status_code == 403, "vendedor 403 admin")
chk(b.get("/ventas/").status_code == 403, "bodeguero 403 ventas")
chk(b.get("/ventas/api/producto?sku=X").status_code == 403, "bodeguero 403 API json")
chk(b.get("/admin/trabajadores").status_code == 403, "bodeguero 403 trabajadores")

# --- bodega: lotes
CAT = {c["nombre"]: c["id"] for c in q("SELECT id, nombre FROM categorias WHERE empresa_id=(SELECT id FROM empresas WHERE rut='76123456-0')")}
chk(len(CAT) == 11 and "Televisores" in CAT, "categorías base creadas")
r = b.post("/bodega/lotes", data=dict(codigo_sku="7801", nombre="Bebida 1,5L", categoria_id=CAT["Bebidas"], marca="Coca-Cola", numero_lote="A1", cantidad_bultos="10", unidades_por_bulto="1", modo_costo="TOTAL", costo="10.000", precio_venta="1.990", stock_critico="3"), follow_redirects=True)
chk("perecible o no perecible" in r.text, "alimento sin perecible rechazado")
r = b.post("/bodega/lotes", data=dict(codigo_sku="7801", nombre="Bebida 1,5L", categoria_id=CAT["Bebidas"], marca="Coca-Cola", es_perecible="0", numero_lote="A1", cantidad_bultos="10", unidades_por_bulto="1", modo_costo="TOTAL", costo="10.000", precio_venta="1.990", stock_critico="3"), follow_redirects=True)
chk("Lote" in r.text and "registrado" in r.text, "lote 1 (inversión total)")
r = b.post("/bodega/lotes", data=dict(codigo_sku="7801", numero_lote="A2", cantidad_bultos="10", modo_costo="UNITARIO", costo="1200", precio_venta="1990"), follow_redirects=True)
chk("registrado" in r.text, "lote 2 (costo unitario, SKU existente)")
r = b.post("/bodega/lotes", data=dict(codigo_sku="7801", numero_lote="A2", cantidad_bultos="1", modo_costo="UNITARIO", costo="1", precio_venta="1990"), follow_redirects=True)
chk("ya fue registrado" in r.text, "lote duplicado rechazado")
r = b.post("/bodega/lotes", data=dict(codigo_sku="9999", numero_lote="X", cantidad_bultos="5", modo_costo="UNITARIO", costo="100", precio_venta="500"), follow_redirects=True)
chk("ingresa el nombre" in r.text, "SKU nuevo sin nombre rechazado")
b.post("/bodega/lotes", data=dict(codigo_sku="CHOC", nombre="Chocolate", categoria_id=CAT["Alimentos"], marca="Sahne", es_perecible="0", numero_lote="C1", cantidad_bultos="5", modo_costo="UNITARIO", costo="300", precio_venta="800"))
# --- leche perecible: bultos x unidades, vencimiento obligatorio
r = b.post("/bodega/lotes", data=dict(codigo_sku="LECHE", nombre="Leche 1L", categoria_id=CAT["Alimentos"], marca="Colún", es_perecible="1", numero_lote="LE1", cantidad_bultos="50", unidades_por_bulto="12", modo_costo="BULTO", costo="9000", precio_venta="1190"), follow_redirects=True)
chk("vencimiento del lote es obligatoria" in r.text, "perecible sin vencimiento rechazado")
r = b.post("/bodega/lotes", data=dict(codigo_sku="LECHE", nombre="Leche 1L", categoria_id=CAT["Alimentos"], marca="Colún", es_perecible="1", numero_lote="LE1", cantidad_bultos="50", unidades_por_bulto="12", modo_costo="BULTO", costo="9000", precio_venta="1190", fecha_vencimiento="2020-01-01"), follow_redirects=True)
chk("ya pasó" in r.text, "lote vencido rechazado")
from datetime import date, timedelta
r = b.post("/bodega/lotes", data=dict(codigo_sku="LECHE", nombre="Leche 1L", categoria_id=CAT["Alimentos"], marca="Colún", es_perecible="1", numero_lote="LE1", cantidad_bultos="50", unidades_por_bulto="12", modo_costo="BULTO", costo="9000", precio_venta="1190", fecha_vencimiento=(date.today()+timedelta(days=60)).isoformat()), follow_redirects=True)
chk("50 x 12 = 600 u." in r.text and "$450.000" in r.text, "lote por cajas 50x12=600, inversión 450.000")
r = b.post("/bodega/lotes", data=dict(codigo_sku="LECHE", numero_lote="LE2", cantidad_bultos="1", modo_costo="UNITARIO", costo="700", precio_venta="1190", fecha_vencimiento=(date.today()+timedelta(days=5)).isoformat()), follow_redirects=True)
chk("registrado" in r.text and "1 x 12 = 12" in r.text, "u. por caja heredadas del producto")
r = b.get("/bodega/?q=LECHE"); chk("51 cajas" in r.text and "Lotes por vencer" in r.text, "stock en cajas + alerta de vencimiento")
# --- redondeo: $10.000 en 3 unidades
b.post("/bodega/lotes", data=dict(codigo_sku="TRI", nombre="Pack", categoria_id=CAT["Limpieza"], marca="Omo", numero_lote="T1", cantidad_bultos="3", modo_costo="TOTAL", costo="10000", precio_venta="5000"))
l = q("SELECT inversion_total, costo_unitario FROM lotes WHERE numero_lote='T1'")[0]
chk(float(l["inversion_total"]) == 10000 and str(l["costo_unitario"]) == "3333.3333", "redondeo: inversión exacta 10.000")
r = b.get("/bodega/lotes"); chk("$9.999" not in r.text and "$10.000" in r.text, "tabla muestra $10.000, no $9.999")
# --- tv con garantía
r = b.post("/bodega/lotes", data=dict(codigo_sku="TV50", nombre="TV 50", categoria_id=CAT["Televisores"], marca="Samsung", numero_lote="TV1", cantidad_bultos="2", modo_costo="UNITARIO", costo="200000", precio_venta="300000"), follow_redirects=True)
chk(q("SELECT meses_garantia FROM productos WHERE codigo_sku='TV50'")[0]["meses_garantia"] == 24, "garantía por defecto de la categoría (24)")
b.post("/bodega/transferencias", data=dict(codigo_sku="TV50", cantidad="2"))
b.post("/bodega/transferencias", data=dict(codigo_sku="LECHE", cantidad="24"))
chk(b.get("/bodega/api/producto?sku=7801").get_json()["producto"]["stock_bodega"] == 20, "API producto stock 20")

# --- transferencias + RN03
r = b.post("/bodega/transferencias", data=dict(codigo_sku="7801", cantidad="25"), follow_redirects=True); chk("Stock insuficiente" in r.text, "transferencia > stock rechazada")
r = b.post("/bodega/transferencias", data=dict(codigo_sku="7801", cantidad="12"), follow_redirects=True); chk("transferidas" in r.text, "transferir 12 a tienda")
b.post("/bodega/transferencias", data=dict(codigo_sku="CHOC", cantidad="2"))

# --- venta POS
def vender(cli, items, medio="DEBITO", archivo=True):
    data = {"items": json.dumps(items), "medio_pago": medio}
    if archivo: data["comprobante"] = png()
    return cli.post("/ventas/api/confirmar", data=data, content_type="multipart/form-data")
r = vender(v, [{"sku": "7801", "cantidad": 13}]); chk(r.status_code == 409 and "Stock insuficiente" in r.get_json()["error"], "RN03 venta > stock tienda")
r = v.get("/ventas/"); chk('type="file"' not in r.text and "adjunta el comprobante" in r.text, "caja sin adjuntar comprobante")
r = vender(v, [{"sku": "7801", "cantidad": 11}, {"sku": "CHOC", "cantidad": 1}]); chk(r.status_code == 200 and r.get_json()["folio"] == 1, "venta 1 confirmada boleta 1")
venta1 = r.get_json()
fila = q("SELECT * FROM ventas WHERE folio=1 AND tipo_documento='BOLETA'")[0]
chk(float(fila["monto_neto"]) == round((11*1990+800)/1.19) and float(fila["monto_iva"]) == 11*1990+800-round((11*1990+800)/1.19), "IVA 19% incluido")
chk(float(fila["monto_total"]) == 11*1990+800, "total correcto")
chk(float(fila["costo_total"]) == 10*1000 + 1*1200 + 300, "costo FIFO correcto (10x1000 + 1x1200 + 300)")
inv = q("SELECT stock_tienda, stock_bodega FROM inventario i JOIN productos p ON p.id=i.producto_id WHERE codigo_sku='7801'")[0]
chk(inv["stock_tienda"] == 1 and inv["stock_bodega"] == 8, "stock descontado tienda 1 bodega 8")
r = v.get(venta1["url_boleta"]); chk("BOLETA" in r.text and "N° 1" in r.text and "Coca-Cola" in r.text, "boleta visible al vendedor con marca")
r = v.get(venta1["url_pdf"]); chk(r.status_code == 200 and r.mimetype == "application/pdf" and r.data[:4] == b"%PDF" and "attachment" in r.headers["Content-Disposition"], "PDF descargable")
chk(not q("SELECT id FROM comprobantes"), "venta sin comprobante al confirmar")
r = v.get(venta1["url_boleta"]); chk("nueva=1" in venta1["url_boleta"] and "Ahora adjunta aquí el comprobante" in r.text, "aviso para adjuntar después de la venta")
r = v.post(venta1["url_boleta"].split("?")[0] + "/comprobante", data={"comprobante": png()}, content_type="multipart/form-data", follow_redirects=True)
chk(r.status_code == 200 and "Ahora adjunta" not in r.text, "comprobante adjuntado en la página de la venta")
comp = q("SELECT id FROM comprobantes")[0]["id"]
chk(v.get(f"/ventas/comprobantes/{comp}").status_code == 200, "vendedor ve su comprobante")
chk(app.test_client().get(f"/ventas/comprobantes/{comp}").status_code == 302, "anónimo no ve comprobante")

# --- atomicidad: venta con 2 items donde el segundo falla -> nada cambia
antes = q("SELECT stock_tienda FROM inventario i JOIN productos p ON p.id=i.producto_id WHERE codigo_sku='CHOC'")[0]["stock_tienda"]
r = vender(v, [{"sku": "CHOC", "cantidad": 1}, {"sku": "7801", "cantidad": 5}]); chk(r.status_code == 409, "venta parcial rechazada")
despues = q("SELECT stock_tienda FROM inventario i JOIN productos p ON p.id=i.producto_id WHERE codigo_sku='CHOC'")[0]["stock_tienda"]
chk(antes == despues and len(q("SELECT id FROM ventas")) == 1, "rollback: sin cambios")

# --- concurrencia: 5 ventas simultáneas del último chocolate
def hilo(res):
    c = app.test_client(); c.post("/login", data=dict(identificador="12345678-5", password="clave1234"))
    res.append(vender(c, [{"sku": "CHOC", "cantidad": 1}]).status_code)
res = []; hs = [threading.Thread(target=hilo, args=(res,)) for _ in range(5)]
[t.start() for t in hs]; [t.join() for t in hs]
chk(res.count(200) == 1 and res.count(409) == 4, f"concurrencia: 1 venta ok, 4 rechazadas {res}")
chk(q("SELECT stock_tienda FROM inventario i JOIN productos p ON p.id=i.producto_id WHERE codigo_sku='CHOC'")[0]["stock_tienda"] == 0, "stock no negativo")

# --- RN06 inmutabilidad en BD
try:
    with app.app_context():
        with db.transaccion() as cur: cur.execute("UPDATE ventas SET monto_total=1 WHERE folio=1")
    chk(False, "trigger update")
except Exception as e: chk("RN06" in str(e), "trigger impide editar venta")
try:
    with app.app_context():
        with db.transaccion() as cur: cur.execute("DELETE FROM ventas WHERE folio=1")
    chk(False, "trigger delete")
except Exception as e: chk("RN06" in str(e), "trigger impide borrar venta")

# --- nota de crédito
chk(v.post(f"/ventas/{venta1['url_boleta'].split('?')[0].split('/')[-1]}/nota-credito", data={"motivo": "error de digitación"}).status_code == 403, "vendedor no emite NC (403)")
vid = venta1["url_boleta"].split("?")[0].split("/")[-1]
r = a.post(f"/ventas/{vid}/nota-credito", data={"motivo": "Cliente devolvió productos"}, follow_redirects=True)
chk("Nota de crédito N° 1 emitida" in r.text, "admin emite NC")
inv = q("SELECT stock_tienda FROM inventario i JOIN productos p ON p.id=i.producto_id WHERE codigo_sku='7801'")[0]
chk(inv["stock_tienda"] == 12, "stock devuelto a tienda")
lotes = q("SELECT cantidad_disponible FROM lotes l JOIN productos p ON p.id=l.producto_id WHERE codigo_sku='7801' ORDER BY l.id")
chk([l["cantidad_disponible"] for l in lotes] == [10, 10], "lotes restituidos")
r = a.post(f"/ventas/{vid}/nota-credito", data={"motivo": "otra vez más"}, follow_redirects=True); chk("ya fue anulada" in r.text, "no se anula dos veces")

# --- mermas RN04
r = b.post("/bodega/mermas", data=dict(codigo_sku="7801", cantidad="2", origen="BODEGA"), follow_redirects=True); chk("motivo" in r.text and "obligatorio" in r.text, "merma sin motivo rechazada")
r = b.post("/bodega/mermas", data=dict(codigo_sku="7801", cantidad="2", origen="BODEGA", motivo="OTRO"), follow_redirects=True); chk("describir la causa" in r.text, "OTRO sin justificación rechazado")
r = b.post("/bodega/mermas", data=dict(codigo_sku="7801", cantidad="2", origen="BODEGA", motivo="DETERIORO_FISICO", observacion="botellas rotas"), follow_redirects=True)
chk("Merma registrada" in r.text and "$2.000" in r.text, "merma registrada a costo FIFO")
r = b.post("/bodega/mermas", data=dict(codigo_sku="7801", cantidad="99", origen="BODEGA", motivo="VENCIMIENTO"), follow_redirects=True); chk("Stock insuficiente" in r.text, "merma > stock rechazada")

# --- conteo y nueva venta para KPIs
b.post("/bodega/conteos", data=dict(codigo_sku="7801", stock_fisico="17"))
r = vender(v, [{"sku": "7801", "cantidad": 4}], medio="EFECTIVO"); chk(r.status_code == 200 and r.get_json()["folio"] == 3, "venta 3 (correlativo continúa)")
# --- garantía, factura, descuento
def vender2(cli, items, **extra):
    data = {"items": json.dumps(items), "medio_pago": "DEBITO", "comprobante": png(), **extra}
    return cli.post("/ventas/api/confirmar", data=data, content_type="multipart/form-data")
r = vender2(v, [{"sku": "TV50", "cantidad": 1}], tipo_documento="FACTURA"); chk(r.status_code == 409 and "factura" in r.get_json()["error"], "factura sin datos de cliente rechazada")
r = vender2(v, [{"sku": "TV50", "cantidad": 1}], descuento="400000"); chk(r.status_code == 409 and "descuento" in r.get_json()["error"], "descuento > subtotal rechazado")
r = vender2(v, [{"sku": "TV50", "cantidad": 1}, {"sku": "LECHE", "cantidad": 2}], tipo_documento="FACTURA", descuento="10.000", cliente_rut="76.086.428-5", cliente_razon_social="Cliente SpA", cliente_giro="Comercio", cliente_direccion="Calle 1")
chk(r.status_code == 200 and r.get_json()["folio"] == 1 and r.get_json()["tipo_documento"] == "FACTURA", "factura N° 1 (folio propio)")
fv = r.get_json()
d = q("SELECT d.meses_garantia_aplicados m, d.fecha_fin_garantia f, v.fecha_hora, v.descuento, v.monto_total FROM detalle_ventas d JOIN ventas v ON v.id=d.venta_id WHERE v.tipo_documento='FACTURA' ORDER BY d.id")
from app.services.ventas import sumar_meses
tv = [x for x in d if x["m"]][0]
chk(tv["m"] == 24 and tv["f"] == sumar_meses(tv["fecha_hora"].date(), 24), "fecha fin garantía = venta + 24 meses")
chk(float(tv["monto_total"]) == 300000 + 2*1190 - 10000, "total con descuento")
chk(sumar_meses(date(2027,1,31), 1) == date(2027,2,28) and sumar_meses(date(2026,11,30), 3) == date(2027,2,28), "suma de meses ajusta fin de mes")
r = v.get(fv["url_boleta"]); chk("Garantía válida por 24 meses" in r.text and "Cliente SpA" in r.text and "IVA (19%)" in r.text, "factura muestra garantía, cliente e IVA")
r = v.get(fv["url_pdf"]); chk(r.data[:4] == b"%PDF" and "factura_000001.pdf" in r.headers["Content-Disposition"], "PDF factura")
leche = q("SELECT l.numero_lote, l.cantidad_disponible FROM lotes l WHERE numero_lote IN ('LE1','LE2') ORDER BY numero_lote")
chk([x["cantidad_disponible"] for x in leche] == [600, 10], "FEFO: sale primero el lote que vence antes")
r = a.get("/admin/"); chk(r.status_code == 200 and "Precisión de inventario" in r.text, "dashboard renderiza")
with app.app_context():
    from app.services import kpis
    from datetime import date
    k = kpis.calcular(q("SELECT id FROM empresas")[0]["id"], date.today().replace(day=1).isoformat(), date.today().isoformat())
chk(k["ppi"] == round(17/18*100, 1), "PPI = 17/18")
chk(k["pmr"] == round(2/(20+5+600+12+3+2)*100, 1), "PMR = 2/642")
chk(k["ventas"]["cantidad"] == 3, "3 ventas confirmadas (1 anulada)")

# --- pantallas
for url in ["/bodega/catalogo", "/admin/trabajadores", "/admin/trabajadores?estado=PENDIENTE", f"/admin/trabajadores/{ana}", "/admin/perdidas", "/admin/auditoria", "/admin/configuracion", "/ventas/historial", "/bodega/", "/bodega/lotes", "/bodega/transferencias", "/bodega/mermas", "/bodega/conteos", "/bodega/movimientos", "/bodega/productos/1", "/ventas/", "/admin/trabajadores/nuevo"]:
    chk(a.get(url).status_code == 200, f"admin GET {url}")
chk(v.get("/ventas/historial").status_code == 200, "vendedor historial")
chk("Ana Soto" in a.get("/ventas/historial").text, "admin ve vendedor en ventas")

# --- configuración y login con marca
import base64
LOGO = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
r = a.post("/admin/configuracion", data=dict(razon_social="Comercial Pepe SpA", nombre_fantasia="Minimarket Pepe", direccion="Av. Siempre Viva 742", telefono="+56 9 1234 5678", logo=(io.BytesIO(LOGO), "logo.png")), content_type="multipart/form-data", follow_redirects=True)
chk("Configuración guardada" in r.text and "Minimarket Pepe" in r.text, "logo y nombre guardados")
r = app.test_client().get("/login?empresa=76123456-0"); chk("Minimarket Pepe" in r.text and "uploads/logos/" in r.text, "login con marca")

r = a.get(fv["url_pdf"]); chk(r.data[:4] == b"%PDF", "PDF con logo y dirección")
# catálogo
r = b.post("/bodega/catalogo", data=dict(nombre="Juguetería", admite_garantia="1", garantia_meses_defecto="3"), follow_redirects=True); chk("Categoría guardada" in r.text, "crear categoría")
r = b.post("/bodega/catalogo", data=dict(tipo="marca", nombre="Lego"), follow_redirects=True); chk("Marca creada" in r.text, "crear marca")
r = b.post("/bodega/catalogo", data=dict(tipo="marca", nombre="Lego"), follow_redirects=True); chk("ya existe" in r.text, "marca duplicada")
pid = q("SELECT id FROM productos WHERE codigo_sku='TRI'")[0]["id"]
r = b.post(f"/bodega/productos/{pid}", data=dict(nombre="Pack", categoria_id=CAT["Tecnología"], marca="Lego", meses_garantia="6", precio_venta="5000", unidades_por_bulto="3", stock_critico="1"), follow_redirects=True)
chk("Producto actualizado" in r.text and q("SELECT meses_garantia FROM productos WHERE id=%s", (pid,))[0]["meses_garantia"] == 6, "editar producto (categoría, marca, garantía)")
# --- aislamiento entre empresas
o = app.test_client()
o.post("/registro/empleador", data=dict(nombre_fantasia="Otra", rut="22222222-2", nombre="O", apellido="T", email="o@x.cl", password="clave1234", password2="clave1234", pregunta_1="COLOR", respuesta_1="rojo", pregunta_2="COMIDA", respuesta_2="pizza"))
chk(o.get(f"/admin/trabajadores/{ana}").status_code == 404, "RN01 ficha ajena 404")
chk(o.get(f"/ventas/{vid}").status_code == 404, "RN01 venta ajena 404")
chk(o.get(f"/ventas/comprobantes/{comp}").status_code == 404, "RN01 comprobante ajeno 404")
chk(o.get("/bodega/api/producto?sku=7801").get_json()["encontrado"] is False, "RN01 SKU ajeno invisible")
chk(o.get("/bodega/productos/1").status_code == 404, "RN01 producto ajeno 404")
chk(o.get(fv["url_pdf"]).status_code == 404, "RN01 PDF ajeno 404")
chk("Coca-Cola" not in o.get("/bodega/catalogo").text, "RN01 marcas aisladas")
chk("Bebida 1,5L" not in o.get("/bodega/").text and "7801" not in o.get("/bodega/").text, "RN01 inventario aislado")

# --- baja
r = a.post(f"/admin/trabajadores/{ana}/estado/baja", follow_redirects=True); chk("Se dio de baja" in r.text, "baja vendedor")
chk(v.get("/ventas/").status_code == 302, "sesión del dado de baja se corta")
chk(len(q("SELECT id FROM ventas WHERE trabajador_id=(SELECT id FROM trabajadores WHERE rut='12345678-5')")) >= 2, "ventas conservadas")

# --- auditoría RN05
n = q("SELECT accion, entidad, COUNT(*) n FROM auditoria GROUP BY accion, entidad")
ents = {(f["accion"], f["entidad"]) for f in n}
for e in [("INSERT","lotes"),("UPDATE","inventario"),("INSERT","ventas"),("INSERT","notas_credito"),("INSERT","perdidas"),("UPDATE","usuarios"),("LOGIN","usuarios"),("UPDATE","empresas")]:
    chk(e in ents, f"auditoría {e}")
# plan vencido
with app.app_context():
    with db.transaccion() as cur: cur.execute("UPDATE empresas SET prueba_hasta = NOW() - INTERVAL 1 DAY WHERE rut='22222222-2'")
chk("/plan-vencido" in o.get("/admin/").location, "plan vencido")
chk(a.get("/no-existe").status_code == 404, "404")

# --- preguntas de seguridad y recuperación de contraseña
base_reg = dict(nombre_fantasia="Tres", rut="76.086.428-5", nombre="T", apellido="R", email="t@x.cl", password="clave1234", password2="clave1234")
r = app.test_client().post("/registro/empleador", data=base_reg); chk("Elige las dos preguntas" in r.text, "registro exige preguntas")
r = app.test_client().post("/registro/empleador", data=dict(base_reg, pregunta_1="COLOR", respuesta_1="a", pregunta_2="COLOR", respuesta_2="b")); chk("deben ser distintas" in r.text, "preguntas distintas")
chk(len(q("SELECT id FROM empresas WHERE rut='76086428-5'")) == 0, "registro inválido no crea empresa")
seg = q("SELECT s.* FROM seguridad_usuarios s JOIN usuarios u ON u.id=s.usuario_id WHERE u.email='pepe@x.cl'")[0]
chk(seg["pregunta_1"] == "MASCOTA" and seg["respuesta_1_hash"].startswith("$2b$") and "toby" not in seg["respuesta_1_hash"].lower(), "respuestas guardadas con bcrypt")
chk("¿Olvidaste tu contraseña?" in app.test_client().get("/login").text, "enlace olvidaste contraseña en login")
rc = app.test_client()
r = rc.post("/recuperar", data=dict(rut="76.123.456-0", nombre="José", apellido="Otro"), follow_redirects=True); chk("no coinciden" in r.text, "recuperar: datos incorrectos")
r = rc.post("/recuperar", data=dict(rut="12.345.678-5", nombre="Ana", apellido="Soto"), follow_redirects=True); chk("no coinciden" in r.text, "recuperar: solo empleadores")
def paso1(c): return c.post("/recuperar", data=dict(rut="76123456-0", nombre="jose", apellido="PEREZ"), follow_redirects=True)
r = paso1(rc); chk("Nombre de su mascota" in r.text and "Ciudad de nacimiento" in r.text, "recuperar: muestra las 2 preguntas")
r = rc.post("/recuperar", data=dict(respuesta_1="Toby", respuesta_2="Santiago"), follow_redirects=True)
chk("Respuestas equivocadas, inténtelo más tarde." in r.text and "Paso 1 de 3" in r.text, "respuesta mala -> error y vuelve al inicio")
r = rc.post("/recuperar", data=dict(password="nueva1234", password2="nueva1234"), follow_redirects=True); chk("Paso 1 de 3" in r.text, "no salta al paso 3 sin responder")
for _ in range(2): paso1(rc); rc.post("/recuperar", data=dict(respuesta_1="x", respuesta_2="y"))
paso1(rc); r = rc.post("/recuperar", data=dict(respuesta_1="Toby", respuesta_2="Valparaíso"), follow_redirects=True)
chk("Respuestas equivocadas" in r.text, "3 fallos -> bloqueado aunque responda bien")
with app.app_context():
    with db.transaccion() as cur: cur.execute("UPDATE seguridad_usuarios SET bloqueado_hasta = NOW() - INTERVAL 1 MINUTE")
paso1(rc); r = rc.post("/recuperar", data=dict(respuesta_1="  TOBY ", respuesta_2="valparaiso"), follow_redirects=True)
chk("Respuestas correctas" in r.text and "Paso 3 de 3" in r.text, "respuestas correctas (sin importar tildes/mayúsculas)")
r = rc.post("/recuperar", data=dict(password="nueva1234", password2="otra1234"), follow_redirects=True); chk("no coinciden" in r.text and "Paso 3 de 3" in r.text, "contraseñas distintas rechazadas")
r = rc.post("/recuperar", data=dict(password="nueva1234", password2="nueva1234"), follow_redirects=True)
chk("Contraseña actualizada. Inicia sesión" in r.text and 'id="identificador"' in r.text, "contraseña cambiada -> vuelve al login")
chk("incorrectos" in app.test_client().post("/login", data=dict(identificador="pepe@x.cl", password="clave1234")).text, "clave antigua ya no sirve")
chk(app.test_client().post("/login", data=dict(identificador="pepe@x.cl", password="nueva1234")).status_code == 302, "ingresa con la nueva clave")
chk(("LOGIN_FALLIDO", "usuarios") in {(f["accion"], f["entidad"]) for f in q("SELECT accion, entidad FROM auditoria")}, "auditoría de intentos fallidos")
# configuración: cambiar preguntas (pide contraseña actual)
ac = app.test_client(); ac.post("/login", data=dict(identificador="pepe@x.cl", password="nueva1234"))
chk("Recuperación de contraseña" in ac.get("/admin/configuracion").text, "configuración muestra preguntas")
r = ac.post("/admin/configuracion/seguridad", data=dict(pregunta_1="DEPORTE", respuesta_1="futbol", pregunta_2="NUM_MASCOTAS", respuesta_2="2", password_actual="mala"), follow_redirects=True)
chk("contraseña actual no es correcta" in r.text, "cambiar preguntas exige contraseña")
r = ac.post("/admin/configuracion/seguridad", data=dict(pregunta_1="DEPORTE", respuesta_1="futbol", pregunta_2="NUM_MASCOTAS", respuesta_2="2", password_actual="nueva1234"), follow_redirects=True)
chk("Preguntas de seguridad guardadas" in r.text and "Deporte favorito" in r.text, "preguntas actualizadas")

# --- caja: lista de productos en tienda con filtro por categoría
a.post(f"/admin/trabajadores/{ana}/estado/reactivar"); v = app.test_client(); v.post("/login", data=dict(identificador="12345678-5", password="clave1234"))
r = v.get("/ventas/"); chk("Elegir de la lista de productos en tienda" in r.text and "filtroCategoria" in r.text, "caja muestra lista de productos")
lp = v.get("/ventas/api/productos").get_json()["productos"]
chk(len(lp) > 0 and all(p["stock_tienda"] > 0 for p in lp), "lista solo con stock en tienda")
cat_id = q("SELECT c.id FROM categorias c JOIN empresas e ON e.id=c.empresa_id WHERE e.rut='76123456-0' AND c.nombre='Bebidas'")[0]["id"]
lb = v.get(f"/ventas/api/productos?categoria={cat_id}").get_json()["productos"]
chk(len(lb) > 0 and all(p["categoria"] == "Bebidas" for p in lb), "filtro por categoría")
chk(v.get("/ventas/api/productos?q=zzzz-no-existe").get_json()["productos"] == [], "filtro por texto")
chk(b.get("/ventas/api/productos").status_code == 403, "bodeguero no usa la lista del POS")
otros = {p["sku"] for p in o.get("/ventas/api/productos").get_json().get("productos", [])} if o.get("/ventas/api/productos").status_code == 200 else set()
chk(not ({p["sku"] for p in lp} & otros), "RN01 lista solo de la propia empresa")
# --- dashboard: gráfico de torta
r = ac.get("/admin/")
chk("graficoTorta" in r.text and "window.TORTAS" in r.text and "Mejor mes" in r.text and "Semanas del mes" in r.text, "dashboard con gráfico de torta")
with app.app_context():
    from app.services import kpis as _k
    emp = q("SELECT id FROM empresas WHERE rut='76123456-0'")[0]["id"]
    t = _k.tortas(emp, "2000-01-01", "2099-12-31")
chk(set(t) == {"meses", "mermas", "productos", "vendedores", "semanas", "categorias"}, "torta: seis vistas")
chk(sum(t["vendedores"]["valores"]) == len(q("SELECT id FROM ventas v WHERE estado='CONFIRMADA' AND empresa_id=%s", (emp,))), "torta: ventas por vendedor cuadran")
chk(len(t["productos"]["etiquetas"]) <= 9, "torta: máximo 8 porciones + Otros")
chk(all(e.startswith("Semana ") for e in t["semanas"]["etiquetas"]), "torta: semanas del mes")
chk("fondo-admin" in r.text and "fondo-bodega" in ac.get("/bodega/").text and "fondo-ventas" in ac.get("/ventas/historial").text, "fondos del empleador por sección")

