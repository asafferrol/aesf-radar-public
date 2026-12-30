#!/bin/bash
# New isolated pilot only; never edits existing repositories, services or cron.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(id -u) == 0 ]] || { echo "Ejecuta con sudo bash install-ubuntu.sh [ruta histórica opcional]"; exit 1; }
[[ -x /usr/bin/python3 ]] || { echo "Falta Python 3 del sistema"; exit 1; }
command -v systemctl >/dev/null
command -v runuser >/dev/null
for path in /opt/aesf-radar360-pilot /etc/aesf-radar360-pilot /var/lib/aesf-radar360-pilot /etc/systemd/system/aesf-radar360-pilot.service; do
 [[ ! -e "$path" ]] || { echo "Ya existe $path. No se sobrescribe nada; actualizar en revisión separada."; exit 1; }
done
/usr/bin/python3 - <<'PY'
import socket
with socket.socket() as s:
    s.bind(("127.0.0.1",8765))
PY
/usr/bin/python3 -m unittest -v test_radar.py test_watch_trace.py
if [[ $# -gt 1 ]]; then echo "Solo un archivo de histórico opcional";exit 1;fi
if [[ $# == 1 ]]; then
 [[ -f "$1" ]] || { echo "Histórico no encontrado";exit 1; }
 /usr/bin/python3 - "$1" <<'PY'
import sys,json
v=json.load(open(sys.argv[1]))
assert isinstance(v,list) or isinstance(v,dict) and isinstance(v.get("items"),list),"Formato de histórico inválido"
PY
fi
id aesfradar360pilot >/dev/null 2>&1 || useradd --system --user-group --no-create-home --shell /usr/sbin/nologin aesfradar360pilot
install -d -m 755 /opt/aesf-radar360-pilot /etc/aesf-radar360-pilot
install -d -m 700 -o aesfradar360pilot -g aesfradar360pilot /var/lib/aesf-radar360-pilot
install -m 644 radar.py watch_trace.py jetstream.py index.html /opt/aesf-radar360-pilot/
install -m 644 catalog.json /etc/aesf-radar360-pilot/
install -m 600 /dev/null /etc/aesf-radar360-pilot/credentials.env
if [[ $# == 1 ]]; then
 install -m 600 -o aesfradar360pilot -g aesfradar360pilot "$1" /var/lib/aesf-radar360-pilot/import-copy.json
 runuser -u aesfradar360pilot -- /usr/bin/python3 /opt/aesf-radar360-pilot/radar.py import --config /etc/aesf-radar360-pilot/catalog.json --db /var/lib/aesf-radar360-pilot/radar.sqlite3 --history /var/lib/aesf-radar360-pilot/import-copy.json
 # Only the temporary copy we created; the original is untouched.
 rm /var/lib/aesf-radar360-pilot/import-copy.json
fi
install -m 644 aesf-radar360-pilot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now aesf-radar360-pilot.service
if ! /usr/bin/python3 - <<'PY'
import time,urllib.request,json
for _ in range(20):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8765/api/health",timeout=2) as r:
            x=json.load(r)
            assert x["catalog_count"]==80
            print("Panel/health accesibles. Capturas externas aún por comprobar.")
            break
    except Exception:time.sleep(1)
else:raise SystemExit("ERROR: panel no accesible")
PY
then
 systemctl disable --now aesf-radar360-pilot.service || true
 echo "Piloto detenido por fallo. Datos y archivos del piloto conservados para diagnóstico."
 exit 1
fi
systemctl is-active aesf-radar360-pilot.service
echo "Piloto instalado en loopback: 127.0.0.1:8765. No publica datos en GitHub."
echo "Verificar: journalctl -u aesf-radar360-pilot.service -n 50 --no-pager"
