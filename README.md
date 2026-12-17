# RDS · Cita previa automatizada (prototipo)

![ci](https://github.com/StarVoyager-code/rds-cita-previa/actions/workflows/ci.yml/badge.svg)

> Un formulario. El sistema verifica el seguro, busca hueco, reserva y devuelve
> la cita confirmada. Todo en local, con datos **ficticios**, sin dependencias
> externas. Interfaz en **castellano, inglés y chino**.

Proyecto de la asignatura. Lee también `PRIVACY.md` (qué se guarda y qué no),
`ARCHITECTURE.md` (cómo está montado), `EQUIPO.md` (reparto en tres dominios) y
`ACCESIBILIDAD.md` (accesibilidad de la interfaz, WCAG 2.1 AA).

---

## 1. Requisitos

* **Python 3.10 o superior** (probado en 3.12). Nada más.
* Ningún paquete de terceros: `requirements.txt` está vacío a propósito.
* Un navegador. Todo corre en `127.0.0.1`, no se abre nada a la red.

## 2. Arranque en un comando

```bash
python seed.py --reset    # crea la base de datos ficticia (determinista)
python -m app             # abre http://127.0.0.1:8000
```

`seed.py` imprime los números de póliza de demostración y el token de acceso de
los dos pacientes precargados. La primera vez hay que leerlo; la base se puede
borrar y regenerar en cualquier momento.

Opciones: `--port 8123`, `--open` (abre el navegador), `--selftest` (comprueba
el montaje sin arrancar el servidor), `--purge` (aplica los plazos de
conservación de `PRIVACY.md` §3; con `--dry-run` sólo informa).

## 3. Guion de demostración (3 minutos)

Todo lo de abajo está pensado para hacerse en directo, sin escribir comandos.

| # | Qué haces | Qué se ve (y por qué importa) |
|---|---|---|
| 1 | Abrir `http://127.0.0.1:8000` | Formulario único. Arriba a la derecha, tres idiomas: **es / en / zh**. Cambiar de idioma no recarga ni pierde lo escrito. |
| 2 | Rellenar: alias `Lince-01`, año `1990`, ciudad **Madrid**, especialidad **Cardiología**, póliza `ALFA-1001`, ventana **7 días** → *Solicitar cita* | La barra de pasos avanza sola: seguro ✓, huecos encontrados. |
| 3 | Elegir el primer hueco → revisar el resumen → *Confirmar cita* | Elegir un hueco no reserva nada: primero se revisa (paso 4 de la barra). Al confirmar, cita con código `RDS-XXXXXX`, lo único que el paciente necesita guardar. |
| 3b | En la cita confirmada → *Añadir al calendario* e *Imprimir*; después, cambiar a **English** o **中文** | Se descarga un `.ics` (fecha, centro, especialidad, código y qué llevar; sin alias ni póliza) que abre el calendario del móvil, e *Imprimir* saca una hoja limpia en negro sobre blanco. Al cambiar de idioma, la pantalla, la hoja impresa y el calendario salen en el idioma nuevo. |
| 4 | **Fallo 1 · póliza no válida**: alias `Lince-02`, póliza `BETA-2002` | Aviso "tu póliza no está en vigor". No se ha guardado nada del paciente. |
| 5 | **Fallo 2 · sin huecos**: alias `Lince-03`, póliza `ALFA-1001`, especialidad **Genética Clínica**, ventana **3 días** | Aviso "no hay huecos en los próximos 3 días". Los hay a partir del día 11: la ventana es el problema, no la agenda. |
| 6 | **Fallo 3 · el hospital rechaza la aseguradora**: alias `Lince-04`, póliza `GAMMA-3001`, especialidad **Rehabilitación** | Aviso "Clínica Ficticia Altamira no trabaja con Aseguradora Gamma Demo". Solo ese centro ofrece Rehabilitación y solo acepta Alfa. |
| 7 | **Extra (reglas de D2)**: póliza `ALFA-1003` (en carencia), `BETA-2001` + **Dermatología** (autorización concedida) y `BETA-2001` + **Traumatología** (autorización caducada) | Tres respuestas distintas: póliza que aún no cubre, cita concedida gracias a la autorización, y autorización caducada |
| 7b | Y las dos básicas: `BETA-2001` + Cardiología (sin autorización) y `ALFA-1002` (no cubre Cardiología) | Dos avisos: autorización previa y cobertura insuficiente |
| 8 | Volver a la cita del paso 3 → *Cancelar cita* | Pasa a `CANCELLED`: el título cambia a «Cita cancelada», un aviso confirma que el hueco vuelve a estar disponible y el botón se desactiva. |
| 9 | *Borrar mis datos* | Desaparecen paciente y cita; el registro de auditoría se conserva con un seudónimo. |
| 9b | Botón **Accesibilidad** (arriba a la derecha) → *Muy grande* y *Contraste alto* | La página entera se adapta, se recuerda al recargar y *Restablecer* la deja como estaba. Es nativo: sin plugins de terceros. |
| 9c | Al final de la página, abrir «¿Dudas con alguna palabra?» | Las palabras del trámite (póliza, carencia, autorización previa…) explicadas en lenguaje claro, en el idioma activo. Mismo sitio en todas las pantallas. |
| 10 | Abrir `http://127.0.0.1:8000/api/health` | `invariants: []`, `pii: []` — la comprobación de integridad y de privacidad, en vivo. |

Números de póliza de demostración (todos ficticios):

| Póliza | Aseguradora | Estado | Qué demuestra |
|---|---|---|---|
| `ALFA-1001` | Seguros Ficticios Alfa | activa, todo cubierto | camino feliz |
| `ALFA-1002` | Seguros Ficticios Alfa | activa, solo Dermatología | cobertura insuficiente |
| `ALFA-1003` | Seguros Ficticios Alfa | activa, **en carencia** (30 días) | póliza que aún no cubre · D2 |
| `BETA-2001` | Mutua Simulada Beta | activa, requiere autorización | autorización previa |
| `BETA-2001` + Dermatología | Mutua Simulada Beta | autorización válida (90 días) | la autorización desbloquea la cita · D2 |
| `BETA-2001` + Traumatología | Mutua Simulada Beta | autorización caducada | vuelve a bloquear · D2 |
| `BETA-2002` | Mutua Simulada Beta | caducada | póliza no vigente |
| `GAMMA-3001` | Aseguradora Gamma Demo | activa | rechazo del hospital |
| `GAMMA-3002` | Aseguradora Gamma Demo | suspendida | póliza no vigente |

Las filas marcadas `· D2` las aporta el dominio de seguros con su propio módulo
de datos de demo (`app/services/insurance/demo_data.py`), y el dominio de
agenda (`app/services/scheduling/demo_data.py`) carga igualmente sus reglas de
duración/solapamiento, capacidad paralela y bloqueos; `seed.py` los invoca
dentro de su transacción, así que `python seed.py --reset` sigue siendo el único
comando necesario.

## 3b. Instalarlo como aplicación

La interfaz es instalable: en Chrome/Edge aparece el icono de instalar en la
barra de direcciones, y en Android «Instalar aplicación» la deja en el cajón de
apps con icono propio y sin barra de direcciones.

* En el propio equipo basta con abrir `http://127.0.0.1:8000` (`localhost` es
  contexto seguro: la instalación funciona).
* Desde el móvil hace falta **HTTPS**: abrir `http://192.168.x.x:8000` no
  habilita la instalación. Con Tailscale: `tailscale serve --bg 443
  http://127.0.0.1:8000` y abrir `https://<equipo>.ts.net` desde el teléfono.

Lo que **no** hace: no guarda copia para usar sin conexión (el service worker no
cachea nada, a propósito: una página cacheada podría mostrar una cita que ya no
existe). El APK nativo está descartado y explicado en `HANDOVER.md` §5.1.

## 4. API (JSON, misma máquina)

| Método | Ruta | Para qué |
|---|---|---|
| `GET` | `/api/catalog` | ciudades, especialidades, idiomas, versiones de contrato |
| `POST` | `/api/match` | verifica el seguro y devuelve huecos |
| `POST` | `/api/appointments` | reserva (hold + confirm + cita, en una transacción) |
| `GET` | `/api/appointments/<código>` | consulta (cabecera `Authorization: Bearer <token>`) |
| `POST` | `/api/appointments/<código>/cancel` | cancela |
| `DELETE` | `/api/me` | derecho de supresión |
| `GET` | `/api/health` | salud de los dominios, invariantes, barrido de PII |
| `GET` | `/api/audit` | registro de auditoría (cabecera `X-Admin-Token`) |

Los errores llegan siempre como `{"error": {"code": "...", "params": {...}}}`.
**El servidor no devuelve texto traducido**: el navegador traduce el código. Por
eso añadir un idioma es añadir un JSON y no tocar Python.

## 5. Pruebas y puerta de ensamblaje

```bash
python -m unittest discover -s tests -t .   # 215 pruebas
python -m contracts.check                   # ¿encajan los tres dominios?
```

`contracts.check` es la puerta entre dominios: `0` verde, `1` una implementación
rompe el contrato, `2` algún dominio no está implementado todavía.

## 6. Estructura

```
app/            servidor HTTP, interfaz, i18n, orquestación
  __main__.py   python -m app
  web.py        rutas, validación, cabeceras de seguridad
  schema.sql    modelo de datos (6 tablas, con restricciones)
  db.py         conexión, transacciones, invariantes, barrido de PII
  security.py   HMAC de pólizas, tokens de acceso
  i18n.py       negociación de idioma + catálogos es/en/zh
  retention.py  plazos de conservación y purga (`--purge`)
  services/     booking.py (D1) · insurance/ (D2) · scheduling/ (D3)
app/static/     interfaz de una sola página (HTML + CSS + JS, sin frameworks)
contracts/      interfaces de los tres dominios + puerta de ensamblaje
contrib/        guiones de cada persona (material de defensa; fuera del ZIP de software)
assets/         plantilla, capturas e iconos de la presentación (material de defensa)
presentacion/   PPT final, variante de estilo y guion-mano (material de defensa)
tests/          pruebas de modelo, flujo, i18n y contratos
seed.py         datos ficticios deterministas
data/           base de datos y clave HMAC (se regenera; no se versiona)
```

## 6b. Empaquetado para entregar

```
python tools/package.py --verify
```

Construye `dist/rds-cita-previa-<fecha>.zip` y su `MANIFEST.txt` (sha256 por
fichero). `--verify` **extrae el archivo en un directorio desechable y lo
ejecuta de verdad**: `seed --reset`, `--selftest`, la suite completa y la puerta
de contratos. Un archivo que no arranca solo no cuenta como entregado.

Nunca entran en el archivo: `data/` (base de datos y clave HMAC), `.git/`,
cachés, `BRIEF.md` y `MENSAJE-EQUIPO.md` (notas internas de trabajo), ni el
material de defensa (`presentacion/`, `assets/`, `contrib/` y sus generadores).
El script lo comprueba releyendo el zip después de crearlo y se niega a
publicarlo si encuentra algo de eso.

Verificación recomendada: comparar el `MANIFEST.txt` adjunto, que lleva el
sha256 de **cada fichero**. Es la comprobación que siempre funciona.

El zip en sí cambia de bytes entre builds porque `BUILD.txt` lleva la hora. Con
`SOURCE_DATE_EPOCH=<epoch>` esa marca se fija y los builds salen idénticos; se
comprobó en tres builds controlados (mismo directorio y directorios distintos),
pero **no se garantiza**: en una pareja de builds se observó una diferencia que
no se pudo reproducir. Por eso la referencia de integridad es el manifiesto, no
el hash del zip.

```
SOURCE_DATE_EPOCH=1765300000 python tools/package.py
```

## 6c. Presentación final (plantilla de la asignatura)

La presentación sigue la plantilla oficial, con sus 11 diapositivas en este orden:
portada, motivación, objetivos, análisis de requisitos, diseño de la interfaz,
arquitectura, tecnologías, implementación, demo, lecciones aprendidas y
conclusiones.

```
python tools/make_template_deck.py
```

Lee `assets/plantilla_presentacion.pptx`, rellena los marcadores y guarda
`presentacion/rds-cita-previa-deck.pptx` (también versionado en el repositorio).
Las capturas están en `assets/screenshots/` y proceden de la ejecución real de la
aplicación (ver `tools/capture_screenshots.mjs`).
No añade ni reordena diapositivas: la plantilla manda. Requiere `python-pptx`,
sólo como herramienta de desarrollo (la aplicación sigue sin dependencias).

El material de defensa (`presentacion/`, `assets/`, `contrib/` y los scripts que
lo generan) **se queda en el repositorio, pero no entra en el ZIP de software**:
la entrega de código no necesita la presentación. `tools/package.py` lo excluye.

## 7. Límites conocidos

* Es un prototipo docente: un solo proceso, `http.server`, sin TLS.
* El token de acceso se emite una vez y no se puede recuperar (no hay correo).
* Las pausas (`hold`) viven en `d3_hold` desde la implementación de D3: sobreviven a un reinicio.
* No hay copias de seguridad; `data/` se reconstruye con `seed.py --reset`.
* Zona horaria: fechas locales sin aritmética de cambio de hora.

El detalle completo, con lo que falta y por qué, está en `HANDOVER.md` (se
cierra en D+13) y en `ARCHITECTURE.md` §8.
