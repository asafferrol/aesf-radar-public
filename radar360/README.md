# AESF RADAR 360 GLOBAL R1 · Piloto privado internacional

30/12/2026 — AESF.
**No sustituye ni publica la versión de producción.** Rama de pruebas autorizada; integración separada bajo `radar360/` y conservación de `index.html`, `data/`, cron y workflow anteriores.

## Auditoría y objetivo
La revisión de main en d656a2fa6cd2df5d933dcb009c6203547ad1614f confirmó tres fuentes RSS (La Voz Ferrol, DOG, BOE), YouTube condicionado a ejecución manual, Mastodon sin integración en collect.py, y GDELT/Bluesky consultados en el navegador. El archivo all.json tenía 349 registros y marca 2026-12-30T01:29:24Z; no representa todo el histórico de AESF. La captura de GitHub Actions no acredita intervalos de 15 minutos. El piloto no cambia el recolector original ni borra sus históricos. Se puede importar el histórico existente como copia.

## Qué está preparado
- 80 entradas de catálogo: 43 rutas de captura habilitadas para **piloto**, 37 pendientes/bloqueadas.
- 39 RSS/Atom y cuatro rutas API públicas: GDELT, Bluesky y dos instancias Mastodon. Incluye Ferrol/Galicia, España, Alemania, Francia, Reino Unido, EE. UU., Canadá, Australia, Japón, Portugal, Italia, UE y ONU. Los endpoints añadidos son candidatos operativos y deben superar prueba de red y revisión de condiciones desde Ubuntu: no todos se han validado en vivo.
- 10 idiomas RSS habilitados para piloto (es, de, en, fr, pt, it, ar, ru, zh, ja), más el gallego candidato (gl; GDELT/Bluesky pueden devolver otros idiomas). Búsqueda sin quitar marcas Unicode salvo normalización diacrítica para comparación. Multilingüe mediante alias manuales configurables y filtro de idioma; **no** es traducción automática universal. GDELT ofrece búsqueda internacional ad hoc y Bluesky publica su API. Mastodon consulta etiquetas de una instancia, no toda la federación.
- El RSS de YouTube acepta IDs de canales (sin clave), al añadir canales válidos en configuración; búsqueda YouTube con revisión de cuota. Facebook Pages e Instagram hashtags tienen adaptadores oficiales preparados, DESACTIVADOS: requiere token, versión Graph, permisos, IDs y revisión documentada. X queda bloqueado por la política coste cero, incluso con una clave. Threads, TikTok, Reddit, Telegram, LinkedIn, Pinterest, Twitch, Vimeo, PeerTube y otras aparecen como pendientes: **no se simula su disponibilidad**. WhatsApp y Discord no se tratan como buscadores públicos universales.
- Captura privada periódica: planificador autónomo con objetivo de ejecución cada 15 min y cadencias por fuente (15–120 min para las rutas habilitadas). Una sola ejecución de ciclo, máximo seis trabajadores, una petición por host, pausa por host, ETag/Last-Modified, retroceso ante errores y Retry-After. Las consultas temáticas públicas se limitan a tres términos por ciclo. No garantiza una publicación nueva cada 15 min; depende de las fuentes y de conectividad. Un request de urllib tiene timeout de red, no límite absoluto de transferencia; respuestas >3 MiB se rechazan.
- SQLite WAL, transacciones, deduplicación, archivo de metadatos institucionales 30 días por defecto, cachés privadas de última captura y vencimiento de fuentes no archivables (24 h). No publicamos textos completos, imágenes, perfiles ni contenidos sociales; se conservan títulos cortos, enlaces, fecha, fuente y lengua. El original de GitHub se conserva. No se escribe ni sincroniza ninguna base de datos o publicación a GitHub.
- Interfaz privada, búsqueda en archivo, opción explícita de consulta en vivo (envía términos solo a GDELT/Bluesky/Mastodon), estados por fuente, filtros y cancelación de búsquedas. Se evita mezclar resultados antiguos. Consulta en vivo limitada a una cada 30 segundos y caché volátil 120 s. No sustituye a buscadores universales.
- Servicio separado, sin nuevas suscripciones, dependencias Python externas ni coste de API autorizado. El servidor Ubuntu existente sigue teniendo su coste habitual. El piloto es local, no accesible por dominio público ni abierto a internet.

## Redes sociales: realidad de acceso
| Red | Estado del piloto | Vía |
|---|---|---|
| Bluesky | Parámetros preparados para verificar desde Ubuntu | https://endpoints.bsky.app/ |
| Mastodon | Dos instancias, etiquetas públicas | https://docs.joinmastodon.org/methods/timelines/ |
| YouTube | RSS pendiente de selección de canales; API desactivada | https://developers.google.com/youtube/data/reference/rest/v3/search/list |
| X | Bloqueado, uso de API de pago | https://docs.x.com/x-api/introduction |
| Facebook | Adaptador en reposo, páginas autorizadas | https://developers.facebook.com/docs/graph-api/reference/page/ |
| Instagram | Adaptador en reposo, cuenta profesional/hashtags según permisos | https://developers.facebook.com/docs/instagram-api/ |
| Meta Content Library (Facebook/Instagram/Threads) | Candidato, solicitud para investigadores elegibles | https://developers.facebook.com/documentation/meta-content-library/get-access |
| TikTok | Candidato, Research API exige aprobación | https://developers.tiktok.com/products/research-api |
| Reddit | Candidato, OAuth/condiciones/borrado | https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki |
| Telegram | Candidato, canales autorizados | https://core.telegram.org/bots/faq |

No se usan APIs de pago ni técnicas para eludir login, paywalls, CAPTCHA, restricciones de API o privacidad. Antes de activar un conector restringido, comprobar el derecho a acceso, cuotas y condiciones de retención. Credenciales solo por variables de entorno en archivo privado root, nunca en GitHub. No se ha solicitado ninguna credencial. Para Meta/YouTube es necesario access_reviewed=true y RADAR_APPROVED_APIS=1, además de habilitar la fuente explícitamente; X sigue bloqueado. Cualquier conector de investigación debe respetar el entorno de investigación autorizado, sin exportar datos prohibidos.

## Prueba local reproducible (sin red)
```bash
python3 -m unittest -v test_radar.py
node --test ui.test.cjs    # Node >=20, si está instalado
bash -n install-ubuntu.sh
```
23 pruebas Python (RSS/Atom, schema, rate limits, errores, persistencia, histórico, multilingüe, protección coste cero, API pública simulada, etc.), 2 pruebas JS con DOM simulado (carreras y errores) superadas. Se verificaron también GET /, /api/search y /api/health en HTTP loopback. Ver resultados adjuntos. No se ha ejecutado navegador real ni ninguna captura real contra las 43 rutas desde el Ubuntu. No se ha validado systemd en el servidor remoto.

## Instalación Ubuntu (únicamente tras acceso autorizado)
Conectarse al Ubuntu existente mediante Tailscale/SSH con el usuario real del servidor. Desde la carpeta radar360 de la rama piloto o ZIP:
```bash
sudo bash install-ubuntu.sh
# O bien conservar una copia de histórico previo (opcional):
# sudo bash install-ubuntu.sh /ruta/real/al/repositorio/data/history.json
```
El instalador ejecuta pruebas, comprueba port 8765, instala en /opt/aesf-radar360-pilot y /etc/aesf-radar360-pilot, usa cuenta de sistema propia y /var/lib/aesf-radar360-pilot, con un servicio nuevo. Si encuentra una instalación previa o colisión de puerto, se detiene sin sobrescribir. No cambia cron ni los servicios existentes. Cada entrada conserva sus próximos intentos y el estado. Reinicio automático y arranque con el sistema.

```bash
systemctl is-active aesf-radar360-pilot.service
systemctl is-enabled aesf-radar360-pilot.service
journalctl -u aesf-radar360-pilot.service -n 50 --no-pager
curl -fsS http://127.0.0.1:8765/api/health
```
Verificar al menos dos ciclos consecutivos, fuentes reales disponibles, errores y backoff; comparar recuentos con histórico y probar desde iPhone vía acceso privado. Acceso remoto del panel solo por túnel SSH (p. ej. en un ordenador Tailscale, `ssh -L 8765:127.0.0.1:8765 USUARIO@SERVIDOR_TAILSCALE` y http://127.0.0.1:8765). No abrir el puerto al público. No almacenar credenciales en el repositorio. 
**Rollback:** `sudo systemctl disable --now aesf-radar360-pilot.service` detiene solo el piloto y conserva su base de datos, original y servicio antiguo. Para producción, revisar por separado publicación, permisos de redistribución, seguridad y carga. El piloto no publica automáticamente en GitHub Pages.

## Investigación complementaria
- RSS documentado NASA/JPL: https://www.nasa.gov/rss-feeds/ y https://www.jpl.nasa.gov/rss/
- Eurostat RSS: https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-detailed-guidelines/catalogue-api/rss
- Tagesschau RSS: https://www.tagesschau.de/infoservices/rssfeeds (uso privado, sin publicación; no archivar).
- BBC: https://operations.bbc.co.uk/platform/feeds/NewsHeadlinesWorldEdition.htm (condiciones de feeds).
- Fuentes municipales/locales en Ferrol y Heilbronn, Google News RSS no oficial, Bing News, operadores de agencias y redes cerradas se mantienen como candidatos. No se utiliza scraping de páginas de login ni endpoints inventados para esos candidatos; deben validarse y autorizarse antes de pasar a captura.

**Estado remoto:** el acceso SSH directo desde el entorno donde se preparó este paquete al servidor Ubuntu por la red privada devolvió "Network is unreachable". AESF CONNECT informó Ubuntu TSMP confirmado pero Ubuntu SSH sin verificar. No se instaló ni inició el servicio remoto ni se efectuó una prueba de captura 24/7 real.
