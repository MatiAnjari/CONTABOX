# ContaBox

Plataforma web multiempresa de gestión de bodega y ventas para PYMEs comerciales. Ataca el **stock fantasma** con trazabilidad completa: cada lote, transferencia, venta, merma y conteo queda registrado y auditado.

**Arquitectura de tres capas**

| Capa | Tecnología | Dónde está |
|---|---|---|
| Presentación | HTML5, Bootstrap 5, JavaScript ES6 (fetch) | `app/templates`, `app/static` |
| Lógica de negocio | Python 3.11+ con Flask | `app/services` (reglas) y `app/*/routes.py` (controladores) |
| Persistencia | MySQL 8.0, InnoDB, 3FN | `database/schema.sql`, `database/triggers.sql`, `app/db.py` |

Producción: Nginx (TLS 1.3) → Gunicorn → Flask en Ubuntu Server 22.04. Los pasos están en [`deploy/DESPLIEGUE.md`](deploy/DESPLIEGUE.md).

---

## Puesta en marcha en tu computador (Windows + VS Code)

Requisitos: Python 3.11 o superior, MySQL 8 encendido y VS Code con la extensión Python.

> Consejo: deja la carpeta fuera de OneDrive (por ejemplo, `C:\proyectos\contabox`) para evitar bloqueos de archivos.

En la terminal de VS Code:

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python init_db.py          # crea la base 'contabox' con tablas y disparadores
python seed_demo.py        # opcional: carga una empresa de prueba con ventas
python run.py
```

Abre <http://127.0.0.1:5000>.

- **El archivo `.env`** ya trae la conexión a MySQL (usuario `root`). Si tu usuario o contraseña son otros, edítalo ahí.
- **Si PowerShell dice que "la ejecución de scripts está deshabilitada"**, ejecuta una vez `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` (responde S) y vuelve a correr `venv\Scripts\activate`.
- `python init_db.py --reset` **borra** la base completa y la crea vacía.
- Para ver los errores con detalle mientras programas, pon `APP_DEBUG=1` en `.env`.

**Usuarios de la demo** (contraseña `demo1234`): administrador `admin@demo.cl`, bodeguero `11.111.111-1`, vendedor `12.345.678-5`.
Las preguntas de seguridad del administrador de la demo son: mascota "Firulais" y color "Azul" (RUT 76.123.456-0, Carla Muñoz).

**Base de MatyTech (3 meses de datos):** ejecuta `python init_db.py --reset` y luego `python seed_matytech.py`, o abre `database/contabox_matytech.sql` en MySQL Workbench y ejecútalo completo. Administrador: RUT `19.957.580-5` (o `admin@matytech.cl`), clave `maty1998`.

> **Importante (cambio de medios de pago):** esta versión cambió la tabla `ventas` (medios Efectivo, Débito y PayPal) y agregó la tabla `paypal_ordenes`. Si tu base es anterior, recárgala con `python init_db.py --reset` y vuelve a cargar MatyTech; `init_db.py` sin `--reset` no modifica tablas existentes.

**¿Ya tenías la base creada con una versión anterior?** Ejecuta `python init_db.py` (sin `--reset`). Agrega las tablas nuevas sin borrar tus datos. Luego entra como empleador a **Configuración → Recuperación de contraseña** y elige tus dos preguntas de seguridad.

---

## Roles y permisos (RBAC)

| Rol | Puede |
|---|---|
| **Administrador** | Configurar la PYME (razón social, nombre, logo, RUT), aprobar o rechazar solicitudes, crear trabajadores con credencial temporal, dar de baja y reactivar, ver el dashboard de KPIs, la auditoría de pérdidas, el registro de ventas, emitir notas de crédito y ver la bitácora completa. También puede entrar a Bodega y Ventas. |
| **Bodeguero** | Recibir lotes con costo, transferir de bodega a tienda, consultar existencias y alertas de stock crítico, registrar mermas justificadas y conteos físicos. |
| **Vendedor** | Usar el punto de venta con lector de código de barras, verificar stock en tiempo real, confirmar ventas, adjuntar después el comprobante de pago en la página de la venta y ver sus propias ventas. |

Cualquier acceso fuera del rol responde **HTTP 403**.

## Reglas de negocio implementadas

| Regla | Implementación |
|---|---|
| **RN01** Aislamiento multiempresa | La empresa se toma siempre de la sesión validada contra la base (`app/__init__.py`). Todas las consultas filtran por `empresa_id`. Si alguien pide un recurso de otra empresa, recibe 404. |
| **RN02** RBAC en backend | Decoradores `rol_requerido` y `solo_admin` en cada ruta (`app/acceso.py`). La API responde con JSON 403. |
| **RN03** Sin stock negativo | Se bloquea la fila con `SELECT … FOR UPDATE`, se valida antes de descontar y además hay restricciones `CHECK (stock >= 0)` en MySQL. Está probado con 5 ventas simultáneas del último producto: solo una pasa. |
| **RN04** Mermas justificadas | `perdidas.motivo` es un ENUM obligatorio (Vencimiento, Deterioro físico, Robo/Hurto, Otro). Con "Otro", la justificación escrita es obligatoria. |
| **RN05** Trazabilidad | Toda escritura inserta en `auditoria` el usuario, la entidad, el id, el detalle, la IP y la fecha y hora en milisegundos, dentro de la misma transacción. La tabla está protegida por disparadores. |
| **RN06** Ventas inmutables | Disparadores en MySQL impiden editar o borrar ventas y su detalle. La anulación se hace solo con una **nota de crédito** del administrador, que devuelve el stock a tienda y restituye los lotes exactos. |
| **ACID** | `db.transaccion()` hace `START TRANSACTION … COMMIT`, con `ROLLBACK` automático ante cualquier error. |

Otras decisiones:

- **Costo real (FIFO):** cada venta y cada merma consume los lotes más antiguos primero (`consumo_lotes`). Así el costo de lo vendido y el %MBO son exactos.
- **Mes gratis:** al registrarse, la empresa recibe `DIAS_PRUEBA` días. Al vencer, el acceso se bloquea sin perder datos. El cobro de la suscripción no está implementado.
- **Comprobantes privados:** se guardan en `archivos_privados/`, fuera de `/static`, y solo se entregan a usuarios autorizados de la misma empresa.
- **Seguridad:** contraseñas con Bcrypt (costo 12), CSRF en todos los formularios y en fetch, cookies HttpOnly y SameSite, solo consultas parametrizadas, validación de tipo y tamaño de archivos, y errores sin trazas para el cliente (quedan en el log del servidor).

## Recuperar contraseña del empleador

- Al registrarse, el empleador elige **2 preguntas de seguridad distintas** entre: nombre de su mascota, comida favorita, color favorito, deporte favorito, ciudad de nacimiento y número de mascotas. Las respuestas se guardan con Bcrypt, igual que las contraseñas, y se comparan sin importar mayúsculas, tildes ni espacios.
- En el login, **¿Olvidaste tu contraseña?** pide el RUT, el nombre y el apellido, y luego las dos preguntas. Si las respuestas son correctas, se escribe la nueva contraseña dos veces y hay que iniciar sesión de nuevo con ella.
- Si alguna respuesta está mal aparece "Respuestas equivocadas, inténtelo más tarde." y el proceso vuelve al inicio. Tras 3 intentos fallidos, la recuperación queda bloqueada 15 minutos y cada intento queda en la auditoría.
- Las preguntas se pueden cambiar en **Configuración**, confirmando la contraseña actual.
- Los trabajadores no usan esta opción: el administrador les genera una credencial temporal desde **Trabajadores**.

## Catálogo, lotes por cajas, garantías y comprobantes

**Catálogo maestro (Bodega → Categorías y marcas)**
- Cada empresa parte con estas categorías: Alimentos, Bebidas, Limpieza, Cuidado personal, Ropa, Tecnología, Electrónica, Televisores, Electrodomésticos, Mueblería y Otros. Puedes agregar, renombrar o desactivar categorías.
- Cada producto pertenece a una **marca**. El mismo artículo de otra marca es otro producto, con su propio SKU y precio. Las marcas se crean solas al escribirlas en la recepción.
- En categorías de **alimentos** es obligatorio indicar si el producto es **perecible** o **no perecible**. Si es perecible, cada lote exige fecha de vencimiento.

**Punto de venta**
- El producto se agrega escaneando o escribiendo su código, o con **Elegir de la lista de productos en tienda**. La lista muestra solo productos con stock en tienda y se filtra por categoría y por nombre, marca o código.

**Recepción de lotes**
- Se piden el código de lote, la cantidad de **cajas o bultos** y las **unidades por caja**. Stock total = cajas × unidades. Por ejemplo, 2 entregas de 25 cajas son 50 cajas; 50 × 12 = 600 unidades.
- El costo se ingresa **por unidad, por caja o como total del lote**. Se guarda la inversión exacta y un costo unitario con 4 decimales. Así, $10.000 en 3 unidades ya no se muestra como $9.999.
- Ventas y mermas consumen primero el lote que **vence antes** (FEFO) y luego el más antiguo (FIFO).
- Las existencias se ven en **unidades** y en **cajas completas** (por ejemplo, "50 cajas + 3 u."). Hay alertas para los lotes que vencen en los próximos 15 días.

**Garantías**
- Las categorías con garantía (Tecnología 12 meses, Electrónica 12, Televisores 24, Electrodomésticos 12, Mueblería 6) asignan esos meses por defecto, y cada producto puede ajustarlos.
- En cada venta se guarda `fecha_fin_garantia = fecha de venta + meses`, ajustando a fin de mes: 31-01 + 1 mes = 28-02.

**Boleta o factura en PDF**
- En el punto de venta eliges **Boleta** o **Factura**. La factura pide RUT, razón social, giro y dirección del cliente. Cada tipo tiene su propio folio correlativo.
- Puedes aplicar un **descuento** en pesos. Los precios incluyen IVA: neto = total ÷ 1,19 e IVA = total − neto.
- En la caja ya no se adjunta nada: al confirmar la venta, el PDF se **descarga automáticamente** y se abre la página de la venta, donde el vendedor adjunta el comprobante de pago (foto o PDF del voucher). Las ventas con PayPal no lo necesitan: quedan con su ID de transacción. Las ventas sin comprobante aparecen como "Pendiente" en el historial.
- El PDF incluye logo, nombre, razón social, RUT, dirección y teléfono de la PYME, el folio, la fecha y hora, el vendedor con su RUT, el medio de pago, el detalle con SKU, producto, marca, cantidad, precio y subtotal, el subtotal, el descuento, el neto, el IVA 19 %, el total y una sección de **garantías** ("Garantía válida por X meses - Vigente hasta: DD/MM/AAAA").
- El PDF se puede volver a descargar desde la página de la venta. La dirección y el teléfono se configuran en **Configuración**.
- Importante: el PDF es un comprobante interno. Para emitir boletas y facturas con validez tributaria se debe integrar un proveedor de documentos electrónicos autorizado por el SII.

## Medios de pago y PayPal simulado

La caja acepta tres medios: **Efectivo**, **Débito** y **PayPal**. Crédito y transferencia ya no existen (la base de datos y el servidor los rechazan).

- **Efectivo:** el vendedor escribe el monto recibido y la caja calcula el **vuelto**. No deja confirmar si el monto no alcanza.
- **Débito:** igual que antes; después se adjunta el voucher en la página de la venta.
- **PayPal:** al pulsar **Cobrar con PayPal** se abre una ventana con la pasarela simulada. El cliente inicia sesión con una cuenta de prueba y paga. Cuando la aprueba, la caja registra la venta sola, captura el pago y abre la boleta con el **ID de transacción**. No hace falta adjuntar comprobante.

**Cuentas de prueba del sandbox** (clave de todas: `sandbox123`):

| Correo | Resultado |
|---|---|
| `comprador@sandbox.contabox.cl` | Aprueba el pago |
| `cliente.demo@sandbox.contabox.cl` | Aprueba el pago |
| `sin.fondos@sandbox.contabox.cl` | Rechaza: fondos insuficientes (`INSTRUMENT_DECLINED`) |

**Cómo funciona por dentro** (imita la Orders API v2 de PayPal, sin conectarse a PayPal ni mover dinero):

1. La caja crea una orden por el total de la venta, calculado en el servidor. Estado `CREATED`. El monto se convierte a dólares con la tasa `PAYPAL_TASA_CLP_USD` (950 por defecto).
2. El cliente paga en `/paypal-sandbox/checkoutnow?token=<orden>`. Estado `APPROVED`.
3. La caja confirma la venta y **captura** el pago dentro de la **misma transacción SQL** que descuenta el stock. Estado `COMPLETED`, y la venta guarda el ID de captura en `ventas.referencia_pago`. Si la venta falla (por ejemplo, falta stock), el ROLLBACK deja el pago sin capturar: al cliente no se le cobra.
4. Si el cliente o el vendedor cancelan, la orden queda `VOIDED`. Las órdenes vencen a los `PAYPAL_MINUTOS_ORDEN` minutos (30).

Controles: el monto aprobado debe ser igual al total de la venta, una orden no se puede usar en dos ventas, una empresa no ve las órdenes de otra y el disparador RN06 impide modificar la referencia de pago de una venta.

**API REST del sandbox** (para mostrarla con Postman o curl). Las credenciales están en `.env` (`PAYPAL_CLIENT_ID`, `PAYPAL_CLIENT_SECRET`):

```bash
# 1. Token (Basic client_id:secret; 'comercio' = RUT de la empresa en ContaBox)
curl -u sb-contabox-cliente:sb-contabox-secreto -d grant_type=client_credentials -d comercio=19957580-5 \
     http://127.0.0.1:5000/paypal-sandbox/v1/oauth2/token
# 2. Crear orden (CLP o USD)
curl -H "Authorization: Bearer <token>" -H "Content-Type: application/json" \
     -d '{"intent":"CAPTURE","purchase_units":[{"amount":{"currency_code":"USD","value":"10.00"}}]}' \
     http://127.0.0.1:5000/paypal-sandbox/v2/checkout/orders
# 3. Abrir el link "approve" en el navegador y pagar con una cuenta de prueba
# 4. Consultar y capturar
curl -H "Authorization: Bearer <token>" http://127.0.0.1:5000/paypal-sandbox/v2/checkout/orders/<id>
curl -X POST -H "Authorization: Bearer <token>" http://127.0.0.1:5000/paypal-sandbox/v2/checkout/orders/<id>/capture
```

Los errores tienen la forma de PayPal: `{"name", "message", "debug_id", "details":[{"issue"}]}`. Por ejemplo, capturar una orden sin aprobar responde 422 `ORDER_NOT_APPROVED`.

## KPIs del dashboard

| Indicador | Fórmula | Meta |
|---|---|---|
| % Precisión de inventario (PPI) | Σ unidades físicas contadas ÷ Σ stock en sistema al contar × 100 (último conteo de cada producto en el período) | ≥ 95 % |
| % Merma y pérdidas (PMR) | Unidades en `perdidas` ÷ unidades ingresadas por lotes × 100 | ≤ 2 % |
| % Margen bruto operacional (MBO) | (Ventas − costo FIFO de lo vendido) ÷ ventas × 100 | ≥ 25 % |

**Gráfico de torta interactivo.** Con los botones sobre el gráfico se elige qué mostrar. Cada porción lleva su valor y su porcentaje, y al lado aparece el resultado destacado con la lista completa:

| Botón | Muestra |
|---|---|
| Mejor mes | Monto vendido por mes (últimos 12 meses hasta la fecha «hasta») |
| Mermas por mes | Costo de las pérdidas por mes (últimos 12 meses) |
| Productos | Unidades vendidas por producto en el período (8 principales + «Otros») |
| Vendedores | Cantidad de boletas o facturas emitidas por cada vendedor en el período |
| Semanas del mes | Monto vendido en cada semana del mes (días 1-7, 8-14, 15-21, 22-28 y 29-31) |
| Categorías | Monto vendido por categoría en el período |

El dashboard también muestra ventas, ganancia bruta, pérdidas, ganancia neta, ventas por día y por vendedor, productos más y menos vendidos, pérdidas por motivo, stock en bodega y en tienda, inventario valorizado y alertas de stock crítico. Todo se filtra por rango de fechas.

## Logo y nombre en el login

En **Configuración**, el administrador sube su logo PNG y define el nombre de fantasía. Para que sus trabajadores vean esa marca, comparte el enlace `…/login?empresa=RUT`, que también lleva al registro de empleados con los datos de la empresa ya completados.

## Hardware

- **Lectores de código de barras USB o Bluetooth:** funcionan como teclado. El campo SKU del POS y de bodega procesa el código al recibir el Enter del lector.
- **Tablets Android:** la interfaz es responsiva, con botones táctiles de 44 px o más y teclado numérico en los campos de cantidad.

## Estructura

```
contabox/
├── run.py                 # arranque (dev) / objeto WSGI para Gunicorn
├── init_db.py             # crea base, tablas y disparadores
├── seed_demo.py           # datos de demostración
├── seed_matytech.py       # tienda MatyTech con 3 meses de operación
├── database/
│   ├── schema.sql         # 20 tablas InnoDB
│   ├── contabox_matytech.sql  # respaldo completo con los datos de MatyTech
│   └── triggers.sql       # inmutabilidad de ventas y auditoría
├── deploy/                # Nginx, Gunicorn, systemd, respaldos, guía
└── app/
    ├── __init__.py        # fábrica, carga de sesión, manejo de errores
    ├── acceso.py          # RBAC y vigencia del plan
    ├── auditoria.py       # RN05
    ├── db.py              # conexión y transacciones ACID
    ├── security.py        # Bcrypt y credenciales temporales
    ├── services/          # lógica de negocio: cuentas, inventario, ventas, kpis
    ├── auth/ admin/ bodega/ ventas/   # controladores por módulo
    ├── paypal_sandbox/    # PayPal simulado: API REST y página de pago
    ├── templates/         # vistas
    └── static/            # CSS, JS, Bootstrap y Chart.js locales, logos
```

## Pruebas automatizadas

```bash
pip install pytest requests
python -m pytest tests -v                          # 230 pruebas: unitarias, integración y seguridad
python tests/prueba_carga.py https://localhost 50  # 50 ventas simultáneas contra el servidor en ejecución
bash tests/prueba_humo.sh https://localhost        # prueba de humo tras un despliegue (Linux)
```

Las pruebas con pytest usan una base aparte, `contabox_pruebas`, que se crea vacía al comenzar: no tocan los datos de `contabox`.
El health check del servidor está en `/salud` y en `deploy/health_check.sh`.
