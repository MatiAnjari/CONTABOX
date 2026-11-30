"""Prueba de carga y concurrencia contra el servidor en ejecución (Nginx + Gunicorn + MySQL).

Simula N vendedores confirmando ventas AL MISMO TIEMPO sobre el mismo producto y mide los tiempos.
Criterios del plan de pruebas: respuesta < 2,0 s, sin errores HTTP 500, stock y folios consistentes.

Uso:  python tests/prueba_carga.py https://localhost 50 [SKU]
Requiere la base de demostración (python seed_demo.py).
"""
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests
import urllib3

urllib3.disable_warnings()
URL = sys.argv[1] if len(sys.argv) > 1 else "https://localhost"
N = int(sys.argv[2]) if len(sys.argv) > 2 else 50
SKU = sys.argv[3] if len(sys.argv) > 3 else None  # opcional: forzar un producto (p. ej. para agotar su stock)
VENDEDOR, CLAVE = "12.345.678-5", "demo1234"


def sesion():
    s = requests.Session()
    s.verify = False  # certificado autofirmado en el entorno de pruebas
    s.trust_env = False
    s.headers["Referer"] = f"{URL}/"  # Flask-WTF exige Referer del mismo sitio en HTTPS, como un navegador
    token = re.search(r'name="csrf_token" value="([^"]+)"', s.get(f"{URL}/login").text).group(1)
    r = s.post(f"{URL}/login", data=dict(identificador=VENDEDOR, password=CLAVE, csrf_token=token), allow_redirects=True)
    assert "/ventas" in r.url, "no se pudo iniciar sesión como vendedor"
    s.headers["X-CSRFToken"] = re.search(r'name="csrf-token" content="([^"]+)"', r.text).group(1)
    return s


def producto(s):
    lista = s.get(f"{URL}/ventas/api/productos").json()["productos"]
    if SKU:
        return next(p for p in lista if p["sku"] == SKU)
    return max(lista, key=lambda p: p["stock_tienda"])


def vender(args):
    s, sku = args
    inicio = time.perf_counter()
    r = s.post(f"{URL}/ventas/api/confirmar", data=dict(items=json.dumps([{"sku": sku, "cantidad": 1}]),
                                                        medio_pago="EFECTIVO", tipo_documento="BOLETA"))
    return r.status_code, time.perf_counter() - inicio, (r.json().get("folio") if r.status_code == 200 else None)


def main():
    sesiones = [sesion() for _ in range(N)]
    p = producto(sesiones[0])
    antes = p["stock_tienda"]
    print(f"Servidor: {URL} | ventas simultáneas: {N} | producto: {p['sku']} ({p['nombre']}) | stock en tienda antes: {antes}")
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=N) as pool:
        resultados = list(pool.map(vender, [(s, p["sku"]) for s in sesiones]))
    total = time.perf_counter() - t0
    tiempos = sorted(t for _c, t, _f in resultados)
    codigos = [c for c, _t, _f in resultados]
    folios = [f for _c, _t, f in resultados if f]
    lista = sesiones[0].get(f"{URL}/ventas/api/productos").json()["productos"]
    despues = next((x["stock_tienda"] for x in lista if x["sku"] == p["sku"]), 0)  # sin stock ya no aparece en la lista
    p95 = tiempos[int(len(tiempos) * 0.95) - 1]
    print(f"Respuestas: {dict((c, codigos.count(c)) for c in sorted(set(codigos)))}")
    print(f"Tiempo total: {total:.2f} s | promedio: {statistics.mean(tiempos):.3f} s | mediana: {statistics.median(tiempos):.3f} s"
          f" | p95: {p95:.3f} s | máximo: {tiempos[-1]:.3f} s")
    print(f"Stock después: {despues} (esperado {antes - codigos.count(200)}) | folios únicos: {len(set(folios))} de {len(folios)}"
          f" | correlativos: {sorted(folios) == list(range(min(folios), min(folios) + len(folios))) if folios else '-'}")
    rechazos = codigos.count(409)
    if rechazos:
        print(f"Ventas rechazadas por stock insuficiente (HTTP 409, RN03): {rechazos}")
    ok = (500 not in codigos and tiempos[-1] < 2.0 and despues == antes - codigos.count(200) and len(set(folios)) == len(folios))
    print("RESULTADO:", "APROBADA" if ok else "RECHAZADA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
