/* Gráfico de torta del dashboard: el empleador elige qué ver y cada porción muestra su valor y porcentaje. */
"use strict";

(() => {
  const COLORES = ["#7c4dff", "#ff4d9d", "#22d3ee", "#fbbf24", "#34d399", "#fb923c",
                   "#3b82f6", "#f43f5e", "#a3e635", "#c084fc", "#2dd4bf", "#facc15"];
  const lienzo = document.getElementById("graficoTorta");
  if (!lienzo || !window.TORTAS) return;

  const formatear = (valor, formato) => {
    if (formato === "pesos") return ContaBox.pesos(valor);
    const n = Math.round(valor).toLocaleString("es-CL");
    return formato === "unidades" ? `${n} u.` : `${n} ${valor === 1 ? "venta" : "ventas"}`;
  };
  /* Versión corta para escribir dentro de la porción: $1,2 M, $350 mil… */
  const corto = (valor, formato) => {
    if (formato !== "pesos") return formatear(valor, formato);
    if (valor >= 1e6) return "$" + (valor / 1e6).toLocaleString("es-CL", {maximumFractionDigits: 1}) + " M";
    if (valor >= 1e4) return "$" + Math.round(valor / 1e3).toLocaleString("es-CL") + " mil";
    return ContaBox.pesos(valor);
  };

  /* Escribe el valor y el porcentaje en el centro de cada porción (se omiten las muy pequeñas). */
  const etiquetas = {
    id: "etiquetasTorta",
    afterDatasetsDraw(chart) {
      const {ctx} = chart;
      const datos = chart.data.datasets[0].data;
      const total = datos.reduce((a, b) => a + b, 0);
      const formato = chart.options.formato;
      const escritas = [];
      chart.getDatasetMeta(0).data.forEach((arco, i) => {
        if (arco.hidden || !total) return;
        const pct = datos[i] / total * 100;
        const {x, y} = arco.tooltipPosition();
        // Las porciones muy chicas o pegadas a otra etiqueta se leen en la leyenda, para que no se encimen.
        if (pct < 5 || escritas.some((p) => Math.abs(p.x - x) < 62 && Math.abs(p.y - y) < 32)) return;
        escritas.push({x, y});
        ctx.save();
        ctx.textAlign = "center";
        ctx.fillStyle = "#fff";
        ctx.shadowColor = "rgba(0, 0, 0, .65)";
        ctx.shadowBlur = 4;
        ctx.font = "700 13px system-ui, sans-serif";
        ctx.fillText(corto(datos[i], formato), x, y - 2);
        ctx.font = "600 12px system-ui, sans-serif";
        ctx.fillText(pct.toLocaleString("es-CL", {maximumFractionDigits: 1}) + " %", x, y + 13);
        ctx.restore();
      });
    },
  };

  let grafico = null;
  const $ = (id) => document.getElementById(id);

  function mostrar(clave) {
    const vista = window.TORTAS[clave];
    const total = vista.valores.reduce((a, b) => a + b, 0);
    const vacia = vista.valores.length === 0 || total === 0;
    $("tortaTitulo").textContent = vista.titulo;
    $("tortaNota").textContent = vista.nota;
    $("tortaVacia").classList.toggle("d-none", !vacia);
    lienzo.parentElement.classList.toggle("d-none", vacia);
    $("tortaLeyenda").innerHTML = "";
    $("tortaDestacado").textContent = "";
    if (grafico) { grafico.destroy(); grafico = null; }
    if (vacia) return;

    const mayor = vista.valores.indexOf(Math.max(...vista.valores));
    $("tortaDestacado").innerHTML = "";
    const titulo = document.createElement("span");
    titulo.className = "d-block small text-body-secondary";
    titulo.textContent = vista.destacado;
    const valor = document.createElement("strong");
    valor.textContent = `${vista.etiquetas[mayor]} · ${formatear(vista.valores[mayor], vista.formato)}`;
    $("tortaDestacado").append(titulo, valor);

    vista.etiquetas.forEach((texto, i) => {
      const li = document.createElement("li");
      li.className = "d-flex align-items-center gap-2 py-1";
      const punto = document.createElement("span");
      punto.className = "punto-torta";
      punto.style.background = COLORES[i % COLORES.length];
      const nombre = document.createElement("span");
      nombre.className = "flex-grow-1";
      nombre.textContent = texto;
      const cifra = document.createElement("span");
      cifra.className = "text-nowrap";
      const pct = (vista.valores[i] / total * 100).toLocaleString("es-CL", {maximumFractionDigits: 1});
      cifra.textContent = `${formatear(vista.valores[i], vista.formato)} · ${pct} %`;
      li.append(punto, nombre, cifra);
      $("tortaLeyenda").append(li);
    });

    grafico = new Chart(lienzo, {
      type: "pie",
      data: {
        labels: vista.etiquetas,
        datasets: [{
          data: vista.valores,
          backgroundColor: vista.etiquetas.map((_, i) => COLORES[i % COLORES.length]),
          borderColor: "#0c0a16",
          borderWidth: 2,
          hoverOffset: 14,
        }],
      },
      options: {
        formato: vista.formato,
        maintainAspectRatio: false,
        layout: {padding: 10},
        plugins: {
          legend: {display: false},
          tooltip: {callbacks: {label: (c) => ` ${formatear(c.parsed, vista.formato)} (${(c.parsed / total * 100).toLocaleString("es-CL", {maximumFractionDigits: 1})} %)`}},
        },
      },
      plugins: [etiquetas],
    });
  }

  document.querySelectorAll('input[name="vistaTorta"]').forEach((r) => r.addEventListener("change", () => mostrar(r.value)));
  mostrar(document.querySelector('input[name="vistaTorta"]:checked').value);
})();
