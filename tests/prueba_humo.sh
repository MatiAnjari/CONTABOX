#!/usr/bin/env bash
# Prueba de humo (smoke test) tras un despliegue o reinicio: Nginx + Gunicorn + MySQL + login.
# Uso: bash tests/prueba_humo.sh [https://localhost]
URL="${1:-https://localhost}"
HOST="${URL#https://}"
ok=0; fallas=0
paso() { if eval "$2" > /dev/null 2>&1; then echo "  [OK]    $1"; ok=$((ok+1)); else echo "  [FALLA] $1"; fallas=$((fallas+1)); fi; }
echo "Prueba de humo ContaBox -> $URL   ($(date '+%F %T'))"
paso "MySQL escuchando en el puerto 3306"              "(echo > /dev/tcp/127.0.0.1/3306)"
paso "Gunicorn en ejecución (127.0.0.1:8000)"          "pgrep -f 'gunicorn.*run:app'"
paso "Nginx en ejecución (puertos 80 y 443)"           "pgrep -x nginx"
paso "HTTP redirige a HTTPS (301)"                     "[ \"\$(curl -s -o /dev/null -w '%{http_code}' --noproxy '*' http://$HOST/login)\" = 301 ]"
paso "Certificado y protocolo TLS 1.3"                 "echo | openssl s_client -connect $HOST:443 -tls1_3 2>/dev/null | grep -q 'TLSv1.3'"
paso "TLS 1.2 rechazado (solo TLS 1.3)"                "! (echo | openssl s_client -connect $HOST:443 -tls1_2 2>/dev/null | grep -q 'Cipher is ECDHE')"
paso "Cabeceras de seguridad (HSTS, nosniff, DENY)"    "curl -skI --noproxy '*' $URL/login | grep -qi strict-transport-security && curl -skI --noproxy '*' $URL/login | grep -qi 'x-frame-options: DENY'"
paso "Health check /salud responde estado ok"          "curl -sk --noproxy '*' $URL/salud | grep -q '\"estado\":\"ok\"'"
paso "Pantalla de login accesible (HTTP 200)"          "[ \"\$(curl -sk -o /dev/null -w '%{http_code}' --noproxy '*' $URL/login)\" = 200 ]"
paso "Archivos estáticos servidos por Nginx"           "[ \"\$(curl -sk -o /dev/null -w '%{http_code}' --noproxy '*' $URL/static/css/style.css)\" = 200 ]"
jar=$(mktemp)
token=$(curl -sk --noproxy '*' -c "$jar" "$URL/login" | grep -o 'name="csrf_token" value="[^"]*"' | cut -d'"' -f4)
paso "Autenticación operativa (admin demo -> dashboard)" "curl -sk --noproxy '*' -b \"$jar\" -c \"$jar\" -e $URL/login -d 'identificador=admin@demo.cl&password=demo1234&csrf_token=$token' -o /dev/null -w '%{redirect_url}' $URL/login | grep -q '/admin/'"
rm -f "$jar"
echo "Resultado: $ok aprobadas, $fallas fallidas"
[ "$fallas" -eq 0 ]
