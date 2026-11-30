#!/usr/bin/env bash
# Health check de ContaBox (Gestión de Disponibilidad, SLA >= 99,5 %). Programar con cron cada 5 minutos:
#   */5 * * * * /opt/contabox/deploy/health_check.sh >> /var/log/contabox-salud.log 2>&1
# Verifica: puerto MySQL 3306, proceso Gunicorn y respuesta de la app a través de Nginx (/salud).
URL="${CONTABOX_URL:-https://localhost/salud}"
ALERTA="${CONTABOX_ALERTA:-soporte@contabox.cl}"
fallas=()
(echo > /dev/tcp/127.0.0.1/3306) 2>/dev/null || fallas+=("MySQL no responde en el puerto 3306")
pgrep -f "gunicorn.*run:app" > /dev/null || fallas+=("Gunicorn no está en ejecución")
respuesta=$(curl -sk --max-time 5 -w ' HTTP %{http_code} %{time_total}s' "$URL") || true
[[ "$respuesta" == *'"estado":"ok"'* ]] || fallas+=("La app no responde OK en $URL")
if ((${#fallas[@]})); then
    mensaje="$(date '+%F %T') ALERTA ContaBox: ${fallas[*]}"
    echo "$mensaje"
    command -v mail > /dev/null && echo "$mensaje" | mail -s "ContaBox caído" "$ALERTA"
    exit 1
fi
echo "$(date '+%F %T') OK  $respuesta"
