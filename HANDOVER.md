# HANDOVER · Estado del sistema, límites y trabajo futuro

> Última actualización: **2026-12-09**. Entrega: **2026-12-16**.
> Este documento responde a tres preguntas: qué hay, qué no hay, y qué haría
> falta para llevar esto más lejos.

---

## 1. Qué se entrega

Un prototipo funcional de cita previa: un formulario, verificación de seguro
simulada, emparejamiento de hospital y franja, reserva atómica y confirmación.
Interfaz en castellano, inglés y chino, con accesibilidad WCAG 2.1 AA. Todo en
local, con datos ficticios y sin dependencias externas.

```
python seed.py --reset     # datos ficticios deterministas
python -m app              # http://127.0.0.1:8000
python -m contracts.check  # ¿encajan los dominios?
```

## 2. Reparto y estado

| Dominio | Alcance | Responsable | Estado |
|---|---|---|---|
| D1 | Orquestación, interfaz, i18n, privacidad, auditoría, retención, integración | Simón | completo |
| D2 | Verificación de seguros (carencia, autorización con caducidad) | David | completo |
| D3 | Directorio de hospitales y franjas | Alexis (@Kyrz95) | entregado el 2026-12-14: duración y huecos contiguos, capacidad > 1, bloqueos, hold persistente, reprogramación atómica (reglas 2.0.0) |
| D4 | Accesibilidad (WCAG 2.1 AA) y vista móvil instalable | David | accesibilidad completa; instalable mínimo de D1 revisado (2026-12-09); calendario e impresión (2026-12-13) |

Los cuatro dominios tienen implementación propia. La rama `d3-alexis` se revisó y
se fusionó el 2026-12-14: 20 pruebas propias, gate 32/32 y suite completa en verde.
El detalle de qué método es de quién está en `OWNERSHIP.md`.

## 3. Puntos de extensión

| Si quieres… | Toca esto | Sin tocar |
|---|---|---|
| Sustituir la aseguradora simulada | `app/services/insurance/**` | nada más |
| Sustituir la agenda de hospitales | `app/services/scheduling/**` | nada más |
| Añadir un idioma | `app/i18n/<código>.json` + `SUPPORTED_LOCALES` | Python de negocio |
| Añadir un cliente (móvil, escritorio, CLI) | ya existe: `README.md` §4 | servidor |
| Cambiar los plazos de conservación | cuatro constantes en `app/retention.py` | nada más |
| Cambiar reglas de elegibilidad | `app/services/insurance/demo.py` + su README | D1 |

El registro `contracts/implementations.py` permite cambiar una implementación
con una variable de entorno (`RDS_IMPL_INSURANCE`, `RDS_IMPL_SCHEDULING`), lo
que es también la forma de hacer un A/B entre la referencia y una versión nueva.

## 4. Límites conocidos (declarados, no accidentes)

1. **Un solo proceso** (`http.server` con hilos). Suficiente para la demo; no es
   un servidor de producción.
2. **Sin TLS propio**: en local se sirve por `127.0.0.1`; para probarlo en un
   móvil hace falta ponerlo detrás de algo con HTTPS (por ejemplo
   `tailscale serve`), porque un service worker y la instalación de una web app
   exigen contexto seguro.
3. **Los `hold` viven en `d3_hold` (SQLite)** desde la implementación de D3
   (2026-12-14): sobreviven reinicios; su caducidad se evalúa al consultarlos.
4. **Sin cifrado en reposo**: lo que se elimina es el dato identificativo
   (póliza hasheada, sin nombre ni contacto), no el fichero. Un despliegue real
   cifraría el disco y restringiría el acceso al sistema de ficheros.
5. **La clave HMAC vive con los datos** (`data/.secret`): copiar la base de
   datos sin la clave deja los hashes sin poder verificarse (no los descifra).
6. **Zona horaria**: fechas locales sin aritmética de cambio de hora.
7. **El alias se puede enumerar**: el servidor avisa si un alias está en uso
   antes de elegir hueco, así que se pueden probar alias para saber si existen.
   Está documentado en `PRIVACY.md`; un sistema real lo evitaría con cuentas
   autenticadas y limitación de peticiones.
8. **Sin notificaciones reales**: ni correo ni SMS. El código de confirmación se
   muestra en pantalla y es lo único que el paciente necesita guardar.
9. **D3 admite capacidad > 1 por franja, D1 sigue con una cita por franja**
   (índice único parcial `ux_appointment_active_slot`): la capacidad nueva es
   real dentro de D3 y está probada, pero el flujo de D1 sólo reserva una por
   franja. Unificarlo exige cambiar el esquema y la orquestación, y se deja
   fuera de la semana de entrega; está anotado aquí para no fingir que no existe.

## 5. Trabajo futuro

Ordenado por relación valor/coste, no por atractivo.

### 5.1 Interfaz móvil

* **Instalable mínimo — hecho el 2026-12-09** (desde D1, con D4 informado):
  `app/static/manifest.webmanifest`, iconos 192/512 + variantes *maskable* +
  `apple-touch-icon`, `theme-color`, `viewport-fit=cover` y áreas seguras en el
  CSS. Además, `web.py` sirve `.webmanifest` como
  `application/manifest+json` (un manifest servido como octet-stream lo rechaza
  el navegador) y hay un service worker de seis líneas **sin caché** que sólo
  satisface el criterio de instalación de algunas versiones de Android.
  Diez pruebas lo vigilan en `tests/test_installability.py`, incluida una que
  falla si alguien empieza a cachear en el worker.
* **PWA completa (descartada por tiempo)**: service worker con caché del shell
  —nunca de `/api`—, pantalla de instalación propia y página de cortesía sin
  conexión. Aporta sobre todo demostrabilidad; no cambia el modelo de datos.
* **APK (no se hace)**: dos caminos, ambos caros para el plazo: TWA
  (Bubblewrap, requiere Node y Android SDK) o reescritura nativa. Se descarta
  conscientemente: el requisito del proyecto es una demo en navegador, y un
  APK añadiría una superficie que no se puede defender en preguntas.

### 5.1b Accesibilidad (D4)

* **Añadir la cita al calendario e imprimirla — hecho el 2026-12-13.**
* Lectura en voz alta de los mensajes, con la voz del navegador: depende de las
  voces instaladas en cada equipo, por eso no entra en la demo.
* Auditoría con una herramienta automática (axe) y prueba con personas
  usuarias; probar también con NVDA y JAWS en Windows.
* Líneas más cortas en pantallas anchas (WCAG 1.4.8, AAA).
  Detalle en `ACCESIBILIDAD.md` §5 y §6.

### 5.2 Autenticación y abuso

* Cuentas de paciente con contraseña o enlace mágico, en lugar del token de un
  solo uso (que hoy no se puede recuperar).
* Limitación de peticiones en `/api/match` y en la comprobación de alias, para
  cerrar la enumeración descrita en §4.7.
* Rotación de la clave HMAC y migración de hashes sin ventana de
  indisponibilidad.

### 5.3 Dominio

* Agenda realista: duración por especialidad, capacidad por franja, festivos y
  bloqueos, reprogramación como liberar+reservar en una transacción.
* `hold` persistente (tabla propia, documentada en `PRIVACY.md`).
* Seguros: red de proveedores concertados, copago, autorizaciones con trámite.

### 5.4 Operación

* Copias de seguridad y restauración probada.
* Cifrado en reposo y gestión de secretos fuera del sistema de ficheros.
* Observabilidad: métricas de latencia por endpoint y alertas de invariantes
  roto.
* Despliegue con contenedor y comprobación de salud automatizada.

## 6. Qué haría primero si hubiera una semana más

1. Terminar D3 con dueño propio y quitar la referencia (§2).
2. Instalable mínimo de §5.1 — una hora, y cambia la percepción en la demo.
3. Limitación de peticiones (§5.2) — es el único punto donde un revisor puede
   decir "esto se puede abusar" con razón.
4. `hold` persistente, para que un reinicio no descarte una reserva en curso.
