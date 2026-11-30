/* Punto de Venta: carrito en memoria, verificación de stock en tiempo real, totales con IVA,
   pago en efectivo (con vuelto), débito o PayPal simulado, confirmación asíncrona
   y descarga automática del comprobante en PDF. */
"use strict";

(() => {
  const carrito = new Map(); // sku -> {sku, nombre, marca, precio, stock, cantidad, garantia}
  const $ = (id) => document.getElementById(id);
  const inputSku = $("sku"), inputCantidad = $("cantidad"), mensaje = $("mensajePos");
  const cuerpo = $("carrito"), btnConfirmar = $("btnConfirmar"), inputDescuento = $("descuento");

  const avisar = (texto, tipo = "danger") => {
    mensaje.className = `mt-2 small text-${tipo}`;
    mensaje.textContent = texto;
  };
  const escapar = (t) => String(t).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const leerPesos = (t) => Number(String(t).replace(/[^\d]/g, "")) || 0;

  function dibujar() {
    cuerpo.innerHTML = "";
    let subtotal = 0, unidades = 0;
    if (carrito.size === 0) {
      cuerpo.innerHTML = '<tr><td colspan="5" class="text-muted text-center py-4">Escanea un producto o elígelo de la lista.</td></tr>';
    }
    carrito.forEach((item) => {
      const linea = item.precio * item.cantidad;
      subtotal += linea; unidades += item.cantidad;
      const garantia = item.garantia ? `<span class="badge badge-garantia ms-1">Garantía ${item.garantia} meses</span>` : "";
      const fila = document.createElement("tr");
      fila.innerHTML = `
        <td><div class="fw-semibold">${escapar(item.nombre)}${garantia}</div>
            <div class="small text-muted">${escapar(item.sku)} · ${escapar(item.marca)} · stock tienda ${item.stock}</div></td>
        <td class="text-end">${ContaBox.pesos(item.precio)}</td>
        <td class="text-center" style="width:110px"><input type="number" class="form-control text-center" min="1" max="${item.stock}" value="${item.cantidad}"></td>
        <td class="text-end">${ContaBox.pesos(linea)}</td>
        <td class="text-end"><button type="button" class="btn btn-sm btn-outline-danger" aria-label="Quitar">✕</button></td>`;
      fila.querySelector("input").addEventListener("change", (e) => {
        const nueva = parseInt(e.target.value, 10);
        if (!(nueva > 0)) { e.target.value = item.cantidad; return; }
        if (nueva > item.stock) { avisar(`Solo hay ${item.stock} u. de ${item.nombre} en tienda.`); e.target.value = item.cantidad; return; }
        item.cantidad = nueva; dibujar();
      });
      fila.querySelector("button").addEventListener("click", () => { carrito.delete(item.sku); dibujar(); });
      cuerpo.appendChild(fila);
    });
    // Precios con IVA incluido: neto = total / 1,19
    const descuento = Math.min(leerPesos(inputDescuento.value), subtotal);
    const total = subtotal - descuento;
    const neto = Math.round(total / 1.19);
    $("tSubtotal").textContent = ContaBox.pesos(subtotal);
    $("tNeto").textContent = ContaBox.pesos(neto);
    $("tIva").textContent = ContaBox.pesos(total - neto);
    $("total").textContent = ContaBox.pesos(total);
    $("resumenUnidades").textContent = `${unidades} unidad${unidades === 1 ? "" : "es"}`;
    btnConfirmar.disabled = carrito.size === 0 || Boolean(pagoPendiente);
    if (typeof calcularVuelto === "function" && $("recibido")) calcularVuelto();
  }

  async function agregar(e) {
    e.preventDefault();
    const sku = inputSku.value.trim().toUpperCase();
    const cantidad = parseInt(inputCantidad.value, 10) || 1;
    if (!sku) return;
    inputSku.value = ""; inputCantidad.value = 1; inputSku.focus();
    await agregarSku(sku, cantidad);
  }

  /** Agrega un producto al carrito verificando el stock en tienda en ese momento (escáner, teclado o lista). */
  async function agregarSku(sku, cantidad) {
    const {ok, data} = await ContaBox.obtenerJSON(`${window.POS.urlProducto}?sku=${encodeURIComponent(sku)}`);
    if (!ok) { avisar(data.error || "Código no encontrado."); return; }
    const actual = carrito.get(data.sku);
    const nuevaCantidad = (actual ? actual.cantidad : 0) + cantidad;
    if (nuevaCantidad > data.stock_tienda) {
      avisar(`Stock insuficiente: ${data.nombre} tiene ${data.stock_tienda} u. en tienda` +
             (data.stock_bodega ? ` (y ${data.stock_bodega} en bodega; pide una transferencia).` : "."));
      return;
    }
    carrito.set(data.sku, {sku: data.sku, nombre: data.nombre, marca: data.marca, precio: data.precio,
                           stock: data.stock_tienda, cantidad: nuevaCantidad, garantia: data.meses_garantia});
    avisar(`${data.nombre} agregado.`, "success");
    dibujar();
  }

  /** Descarga el PDF con un enlace temporal (queda en la carpeta Descargas del navegador). */
  async function descargar(url) {
    try {
      const respuesta = await fetch(url, {credentials: "same-origin"});
      if (!respuesta.ok) return;
      const blob = await respuesta.blob();
      const nombre = (respuesta.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/);
      const enlace = document.createElement("a");
      enlace.href = URL.createObjectURL(blob);
      enlace.download = nombre ? nombre[1] : "comprobante.pdf";
      document.body.appendChild(enlace);
      enlace.click();
      setTimeout(() => { URL.revokeObjectURL(enlace.href); enlace.remove(); }, 1000);
    } catch (e) { /* si falla, el documento sigue disponible en la página de la venta */ }
  }

  const medioActual = () => (document.querySelector('input[name="medio_pago"]:checked') || {}).value;
  const totalActual = () => leerPesos($("total").textContent);
  const panelPaypal = $("panelPaypal"), estadoPaypal = $("paypalEstado");
  const btnPaypalAbrir = $("btnPaypalAbrir"), btnPaypalCancelar = $("btnPaypalCancelar");
  let pagoPendiente = null; // {orden, resolver}

  /** Muestra la ayuda y los paneles según el medio de pago elegido. */
  function actualizarMedio() {
    const medio = medioActual();
    $("panelEfectivo").classList.toggle("d-none", medio !== "EFECTIVO");
    panelPaypal.classList.toggle("d-none", medio !== "PAYPAL");
    $("ayudaPago").textContent = medio === "PAYPAL"
      ? "Se abre la ventana de PayPal para que el cliente pague. Al aprobarse, la venta se confirma sola y el pago queda registrado con su ID de transacción."
      : "Al confirmar se descarga el documento en PDF. Después adjunta el comprobante de pago en la página de la venta.";
    if (!pagoPendiente) btnConfirmar.textContent = medio === "PAYPAL" ? "Cobrar con PayPal" : "Confirmar venta";
    calcularVuelto();
  }

  function calcularVuelto() {
    const recibido = leerPesos($("recibido").value), total = totalActual();
    const vuelto = $("vuelto");
    if (!recibido) { vuelto.textContent = "$0"; vuelto.className = "fw-semibold"; return; }
    vuelto.textContent = recibido >= total ? ContaBox.pesos(recibido - total) : `faltan ${ContaBox.pesos(total - recibido)}`;
    vuelto.className = `fw-semibold ${recibido >= total ? "text-success" : "text-danger"}`;
  }

  /** Datos del carrito listos para enviar al servidor. */
  function datosVenta() {
    const datos = new FormData($("formVenta"));
    datos.set("descuento", String(leerPesos(inputDescuento.value)));
    datos.append("items", JSON.stringify([...carrito.values()].map((i) => ({sku: i.sku, cantidad: i.cantidad}))));
    return datos;
  }

  async function postJSON(url, datos) {
    const respuesta = await fetch(url, {
      method: "POST", body: datos, credentials: "same-origin",
      headers: {"X-CSRFToken": ContaBox.csrf(), Accept: "application/json"},
    });
    const data = await respuesta.json().catch(() => ({error: "Respuesta inválida del servidor."}));
    return {ok: respuesta.ok, data};
  }

  /** Registra la venta en el servidor (descuenta stock y, con PayPal, captura el pago en la misma transacción). */
  async function enviarVenta(datos) {
    const {ok, data} = await postJSON(window.POS.urlConfirmar, datos);
    if (!ok) { avisar(data.error || "No se pudo registrar la venta."); return false; }
    const doc = data.tipo_documento === "FACTURA" ? "Factura" : "Boleta";
    avisar(`Venta registrada: ${doc} N° ${data.folio}. Descargando PDF…`, "success");
    await descargar(data.url_pdf);
    window.location.href = data.url_boleta;
    return true;
  }

  /** Espera a que el cliente apruebe o cancele: aviso de la ventana de PayPal o consulta cada 2 segundos. */
  function esperarAprobacion(orden, ventana) {
    return new Promise((resolver) => {
      pagoPendiente = {orden, resolver};
      let cerradaVeces = 0;
      const consultar = async () => {
        if (!pagoPendiente || pagoPendiente.orden.orden_id !== orden.orden_id) return;
        const {ok, data} = await ContaBox.obtenerJSON(`${window.POS.urlPaypalOrden}/${encodeURIComponent(orden.orden_id)}`);
        if (ok && data.estado !== "CREATED") { terminar(data.estado); return; }
        // Si el cliente cerró la ventana sin pagar, se da un margen y se cancela la orden.
        if (ventana && ventana.closed && ++cerradaVeces >= 3) { await cancelarOrden(); return; }
        pagoPendiente.temporizador = setTimeout(consultar, 2000);
      };
      const terminar = (estado) => {
        if (!pagoPendiente) return;
        clearTimeout(pagoPendiente.temporizador);
        window.removeEventListener("message", alMensaje);
        pagoPendiente = null;
        resolver(estado);
      };
      const alMensaje = (e) => {
        if (e.origin === window.location.origin && e.data && e.data.paypal && e.data.orden === orden.orden_id) {
          terminar(e.data.estado);
        }
      };
      window.addEventListener("message", alMensaje);
      pagoPendiente.terminar = terminar;
      pagoPendiente.temporizador = setTimeout(consultar, 2000);
    });
  }

  async function cancelarOrden() {
    if (!pagoPendiente) return;
    const {orden, terminar} = pagoPendiente;
    await postJSON(`${window.POS.urlPaypalOrden}/${encodeURIComponent(orden.orden_id)}/cancelar`, new FormData());
    terminar("VOIDED");
  }

  async function cobrarPaypal(datos) {
    // La ventana se abre antes de esperar al servidor para que el navegador no la bloquee.
    // Nombre único por cobro: así nunca se reutiliza una ventana de un pago anterior.
    const nombreVentana = "paypal-" + Date.now();
    let ventana = window.open("", nombreVentana, "width=480,height=760");
    if (ventana) ventana.document.write("<p style='font-family:sans-serif;padding:2rem'>Conectando con PayPal…</p>");
    const {ok, data: orden} = await postJSON(window.POS.urlPaypalOrden, datos);
    if (!ok) { if (ventana) ventana.close(); avisar(orden.error || "No se pudo iniciar el pago PayPal."); return; }
    btnPaypalAbrir.href = orden.url_aprobacion;
    btnPaypalAbrir.target = nombreVentana;
    btnPaypalAbrir.classList.remove("d-none");
    btnPaypalCancelar.classList.remove("d-none");
    if (ventana) ventana.location.href = orden.url_aprobacion;
    estadoPaypal.innerHTML = `Esperando que el cliente pague <strong>USD ${orden.monto_usd.toFixed(2)}</strong>` +
      ` (${ContaBox.pesos(orden.monto_clp)}) en PayPal… Orden ${escapar(orden.orden_id)}` +
      (ventana ? "" : "<br>El navegador bloqueó la ventana: usa el botón «Abrir ventana de pago».");
    btnConfirmar.textContent = "Esperando pago PayPal…";
    const estado = await esperarAprobacion(orden, ventana);
    btnPaypalAbrir.classList.add("d-none");
    btnPaypalCancelar.classList.add("d-none");
    if (estado !== "APPROVED") {
      estadoPaypal.textContent = "El pago PayPal se canceló. No se cobró nada al cliente.";
      avisar("Pago PayPal cancelado. La venta no se registró.", "warning");
      return;
    }
    estadoPaypal.textContent = "Pago aprobado por el cliente. Registrando la venta y capturando el pago…";
    datos.set("paypal_orden", orden.orden_id);
    if (!(await enviarVenta(datos))) {
      estadoPaypal.textContent = "La venta no se registró, así que el pago no se capturó (al cliente no se le cobra).";
    }
  }

  async function confirmar(e) {
    e.preventDefault();
    if (carrito.size === 0 || pagoPendiente) return;
    const medio = medioActual();
    const recibido = leerPesos($("recibido").value);
    if (medio === "EFECTIVO" && recibido && recibido < totalActual()) {
      avisar(`El efectivo recibido no alcanza: faltan ${ContaBox.pesos(totalActual() - recibido)}.`);
      return;
    }
    const datos = datosVenta();
    btnConfirmar.disabled = true;
    btnConfirmar.textContent = "Procesando…";
    try {
      if (medio === "PAYPAL") await cobrarPaypal(datos);
      else await enviarVenta(datos);
    } catch (err) {
      avisar("Sin conexión con el servidor. La venta no se registró.");
    } finally {
      actualizarMedio();
      btnConfirmar.disabled = carrito.size === 0;
    }
  }

  document.querySelectorAll('input[name="medio_pago"]').forEach((r) => r.addEventListener("change", actualizarMedio));
  $("recibido").addEventListener("input", calcularVuelto);
  btnPaypalCancelar.addEventListener("click", cancelarOrden);
  window.addEventListener("beforeunload", () => { if (pagoPendiente) navigator.sendBeacon && cancelarBeacon(); });
  function cancelarBeacon() {
    const f = new FormData();
    f.append("csrf_token", ContaBox.csrf());
    navigator.sendBeacon(`${window.POS.urlPaypalOrden}/${encodeURIComponent(pagoPendiente.orden.orden_id)}/cancelar`, f);
  }

  document.querySelectorAll('input[name="tipo_documento"]').forEach((r) => r.addEventListener("change", () => {
    const factura = document.getElementById("td-factura").checked;
    $("datosFactura").classList.toggle("d-none", !factura);
    $("datosFactura").querySelectorAll("input").forEach((i) => { i.required = factura; });
  }));
  /* Lista de productos en tienda: filtro por categoría y texto; "Agregar" suma 1 unidad al carrito. */
  const lista = $("listaProductos"), filtroCategoria = $("filtroCategoria"), filtroTexto = $("filtroTexto");
  let esperaFiltro = null;
  async function cargarLista() {
    const params = new URLSearchParams({categoria: filtroCategoria.value, q: filtroTexto.value.trim()});
    lista.innerHTML = '<div class="text-muted small p-2">Cargando…</div>';
    const {ok, data} = await ContaBox.obtenerJSON(`${window.POS.urlProductos}?${params}`);
    if (!ok) { lista.innerHTML = '<div class="text-danger small p-2">No se pudo cargar la lista.</div>'; return; }
    if (data.productos.length === 0) {
      lista.innerHTML = '<div class="text-muted small p-2">No hay productos con stock en tienda para este filtro.</div>';
      return;
    }
    lista.innerHTML = "";
    data.productos.forEach((p) => {
      const fila = document.createElement("div");
      fila.className = "producto-pos d-flex align-items-center gap-2";
      fila.innerHTML = `
        <div class="flex-grow-1 min-w-0">
          <div class="fw-semibold text-truncate">${escapar(p.nombre)} <span class="text-body-secondary fw-normal">· ${escapar(p.marca)}</span></div>
          <div class="small text-body-secondary">${escapar(p.sku)} · ${escapar(p.categoria)} · ${p.stock_tienda} en tienda</div>
        </div>
        <div class="text-nowrap fw-semibold">${ContaBox.pesos(p.precio)}</div>
        <button type="button" class="btn btn-sm btn-marca">Agregar</button>`;
      fila.querySelector("button").addEventListener("click", () => agregarSku(p.sku, 1));
      lista.appendChild(fila);
    });
  }
  $("listaPos").addEventListener("toggle", (e) => { if (e.target.open) cargarLista(); });
  filtroCategoria.addEventListener("change", cargarLista);
  filtroTexto.addEventListener("input", () => { clearTimeout(esperaFiltro); esperaFiltro = setTimeout(cargarLista, 250); });

  inputDescuento.addEventListener("input", dibujar);
  $("formEscaneo").addEventListener("submit", agregar);
  $("formVenta").addEventListener("submit", confirmar);
  dibujar();
  actualizarMedio();
})();
