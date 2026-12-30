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
- SQLite WAL, transacciones, deduplicación, archivo de metadatos institucionales 30 días por defecto, cachés privadas de última captura y vencimiento de fuentes no archivables (24 h). No publicamos textos completos, imágenes, perfiles ni contenidos sociales; se conservan títulos cortos, enlaces, fecha, fuente y lengua en privado; la revisión de trazabilidad añade identificadores públicos de cuenta asociados a eventos durante la caché. El original de GitHub se conserva. No se escribe ni sincroniza ninguna base de datos o publicación a GitHub.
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

## Trazabilidad 360 · seguimiento persistente y origen observable (revisión 2)

El panel privado incorpora el registro de seguimientos por palabra, hashtag exacto o conjunto de términos (todos/cualquiera/frase literal, insensible a mayúsculas y tildes; hasta 25 activos). No remite consultas a APIs de pago. Cada fuente rota sus propias consultas programadas: las frecuencias y el límite de resultados no equivalen a búsqueda exhaustiva. La resolución de visualización (1 s / 1 min) es independiente de la cadencia de la fuente; el panel vuelve a consultar únicamente la base de datos local cada segundo.

- Registra instante de detección UTC, primera y última detección, fecha declarada de publicación si existe, fecha de indexación del proveedor si existe, latencias separadas, método, fuente, enlace y huella SHA-256 de los metadatos de la primera detección (no firma de autenticidad). Para GDELT se distingue expresamente la fecha de indexación de la de publicación.
- Para publicaciones públicas Bluesky y Mastodon, conserva el identificador de cuenta facilitado por la fuente vinculado a la coincidencia durante la caché privada; no infiere identidad civil ni cruza perfiles entre redes. Distingue originales, respuestas, citas y republicaciones cuando el protocolo lo confirma. Una republicación Bluesky solo se atribuye si el original está identificado en el seguimiento; su enlace conduce a la publicación original, no a una URL de repost inexistente.
- El origen presentado es **el original fechado más antiguo observado y retenido por fuente**, no el primer uso mundial ni el creador demostrado del hashtag. Fechas declaradas por autores y tiempos de proveedor pueden variar; no se ocultan deltas negativos. No se reconstruyen reposts o conversaciones que la fuente no aporta.
- Dos escalas: segundos en las detecciones retenidas y minutos en conteos agregados sin identidad/enlaces, más histórico diario UTC hasta 30 días. Un cero es cero detecciones del radar, no necesariamente cero publicaciones. Los agregados cuentan coincidencias por seguimiento/fuente; una publicación en dos seguimientos cuenta dos veces en la vista conjunta. Los registros sociales identificables caducan por defecto a las 24 h; metadatos de fuentes archivables y agregados a los 30 días. La eliminación de una publicación observada en el flujo retira su contenido/enlace del ledger y caché; el agregado anónimo de detecciones no se revierte. No se conserva una lista de perfiles ni contenido completo.
- Registra por fuente las consultas previstas, inicio/fin, resultado, incidencia y cantidades confirmadas o no; un intento interrumpido queda explícito. Las consultas programadas pueden ser parciales o limitadas por cuotas. Las 37 fuentes pendientes/bloqueadas conservan su estado de disponibilidad.
- UI y API exclusivamente loopback: `POST /api/watch` con `{"terms":["#Ferrol","vivienda"],"mode":"all"}`; `GET /api/trace?watch=<id>&resolution=1` devuelve coincidencias recientes, series, agregados, orígenes y registro de intentos. Usar un túnel SSH; no exponer a Internet. Para desactivar un seguimiento sin borrar históricos, parar el servicio y ajustar `watches.active=0` en la base privada con administración local autorizada. Repetir el alta reactiva el seguimiento.

### Bluesky Jetstream: segundos, no garantía universal

Adaptador opcional `jetstream.py` para el WebSocket público legado v1 de Bluesky:
`wss://jetstream1.us-east.bsky.network/subscribe` con colecciones de publicaciones y reposts. Filtra términos localmente; no guarda mensajes no coincidentes. Agrupa escrituras de coincidencias, conserva el cursor confirmado, deduplica repeticiones y registra cortes y reconexiones. El campo time_us es tiempo del proveedor, no necesariamente publicación. La reanudación del cursor es de mejor esfuerzo; no es búsqueda histórica completa. Una repetición tras la caducidad de la caché puede contarse de nuevo. El piloto no acredita continuidad, rendimiento o latencia real en Ubuntu.

**Por defecto desactivado:** primero comprobar red, ancho de banda/CPU, disponibilidad y política gratuita. Con consentimiento del administrador del Ubuntu, verificar si `/usr/bin/python3 -c 'import websockets; print(websockets.__version__)'` funciona. Si falta, revisar el paquete gratuito de Ubuntu `python3-websockets` (no se instala automáticamente, no se usa ningún proveedor de pago). Después de instalar el piloto y comprobar su estado, cambiar exclusivamente `jetstream.enabled` en `/etc/aesf-radar360-pilot/catalog.json` a true y reiniciar el servicio piloto. Crear un seguimiento de prueba antes de esperar conexión. Examinar registro del flujo, CPU, tráfico, latencia, continuidad y acceso a los datos antes de aprobar operación permanente. El flujo completo de las colecciones puede requerir recursos significativos; no se presupone que el Ubuntu existente pueda mantenerlo sin impacto.

Documentación oficial: https://bsky.network/docs/jetstream/ y https://github.com/bluesky-social/bsky/blob/main/packages/jetstream/README.md (distingue v1 de v2). X tiene búsqueda histórica y stream filtrado, pero API por uso: https://docs.x.com/x-api/introduction. X, Facebook, Instagram y demás redes cerradas permanecen sujetas a acceso autorizado y coste cero; no se simula su disponibilidad.

### Pruebas reproducibles de la revisión 2

`python3 -m unittest -v test_radar.py test_watch_trace.py` — 30 pruebas locales correctas, incluyendo límites de términos, duplicados, fechas de proveedor, orígenes observados, repost conocido, replay duplicado, borrados, errores frente a vacío y rotación independiente por fuente. `node --test ui.test.cjs` — 2 pruebas de concurrencia y fallo parcial correctas. Comprobaciones HTTP locales de 5 rutas/operaciones (+ filtro por watch, sin tráfico remoto), sintaxis JavaScript de ambos scripts y Bash correctas. Consultar los tres archivos de resultados. No se ha comprobado flujo real de Bluesky ni instalado en Ubuntu.
