# OWNERSHIP · Reparto de dominios y trazabilidad

> Este fichero es el registro de **quién es responsable de qué**. Se actualiza
> la misma semana en que cambia algo, no al final. Si hay una discrepancia,
> manda este documento más el historial de ficheros, no la memoria de nadie.

Reparto acordado el **2026-11-25**. Estado a fecha de la última actualización:
la columna *GitHub* queda vacía hasta que cada persona confirme su usuario y
acepte la invitación al repositorio; en cuanto ocurre, se rellena aquí.

| Dominio | Alcance | Responsable | GitHub | Estado |
|---|---|---|---|---|
| **D1** | Orquestación, interfaz de paciente, i18n (es/en/zh), privacidad, auditoría, retención de datos, integración y empaquetado | Simón | `@StarVoyager-code` | en curso |
| **D2** | Verificación de seguros (aseguradora simulada) | David | `@davidpill47` | implementado (reglas 2.0.0) |
| **D3** | Directorio de hospitales y motor de franjas | Alexis | `@Kyrz95` | implementado (reglas 2.0.0) |
| **D4** | Accesibilidad (WCAG 2.1 AA) y vista móvil instalable desde el navegador | David | `@davidpill47` | accesibilidad completa; instalable mínimo hecho desde D1, revisado por D4 el 2026-12-09 |

> **Cómo se asigna.** Cada persona escribe en el grupo "yo D2" o "yo D3", y
> entonces se cambia `(sin asignar)` por su nombre y su usuario de GitHub. La
> asignación no es papeleo: en la defensa se pregunta por el dominio que cada
> uno firma aquí, y `git log` dice quién tocó qué. Las dos cosas tienen que
> contar la misma historia.

---

## Ficheros por dominio

| Dominio | Ficheros propios | Tablas propias |
|---|---|---|
| D1 | `app/web.py`, `app/__main__.py`, `app/i18n/**`, `app/i18n.py`, `app/services/booking.py`, `app/security.py`, `app/audit.py`, `app/db.py`, `app/config.py`, `app/schema.sql`, `seed.py`, `tests/test_*.py` | `patient`, `appointment`, `audit_log` |
| D2 | `app/services/insurance/**` | `policy`, `d2_*` |
| D3 | `app/services/scheduling/**` | `hospital`, `slot` |
| D4 | `app/static/**`, `ACCESIBILIDAD.md`, `tests/accessibility/**` | — |

### Reglas de cambio (decididas el 2026-12-09)

| Zona | Regla |
|---|---|
| Tus ficheros | Directo a `main`, sin pedir permiso a nadie |
| Ficheros de otro dominio | **Rama + PR**, o un *issue* con la prueba que falla. **No se corrige en `main`** |
| `contracts/**` y `tests/contracts/**` | Congelados: cualquier cambio exige versión nueva y aviso en el grupo |
| Decisiones de producto (comportamiento visible) | Se hablan antes, aunque el cambio sea pequeño |

El motivo de la segunda fila no es desconfianza: en la integración final los
cambios de un fichero tienen que pasar por un único sitio, y a siete días de la
entrega la decisión de qué se toca la toma una sola persona por fichero.

Compartido y **congelado** (cambiarlo requiere avisar en el grupo):
`contracts/**` y `tests/contracts/**`.

---

## Registro de entregas

| Fecha | Entrega | Dominio | Notas |
|---|---|---|---|
| 2026-11-25 | Modelo de datos, `seed.py` determinista, `ARCHITECTURE.md`, `PRIVACY.md` (borrador), 12 pruebas | D1 | D+2 cumplido |
| 2026-11-25 | Contratos v1.0/v1.1 (`insurance_v1`, `scheduling_v1`), códigos de error, 32 casos de contrato, `contracts.check`, i18n es/en/zh | D1 | puerta de ensamblaje lista |
| 2026-11-25 | Implementación de referencia D2/D3 (esqueleto, sin profundidad de negocio) | D1 | **sustituible**: el dueño del dominio puede reescribirla |
| 2026-11-25 | Orquestación (`booking.py`), HTTP (`web.py`, `__main__.py`), interfaz es/en/zh de una página, 79 pruebas, `README.md` con guion de demo | D1 | D+5 cumplido: flujo completo |
| 2026-11-29 | Implementación de D2: reglas 2.0.0, tablas `d2_*`, 23 pruebas propias (`tests/insurance/`), datos de demo, README del dominio | D2 | contrato en verde, sin *skips* |
| 2026-12-02 | Revisión e integración de D2 en `main` (merge `--no-ff`): gate verde 32/32, 114 pruebas, contratos y ficheros de D1 sin tocar | D1 | revisión previa a la integración |
| 2026-12-02 | `seed.py` invoca los datos de demo del dominio (`demo_data.load`) dentro de su transacción; guion de demo actualizado con las tres pólizas nuevas | D1 | la demo sigue siendo un solo comando |
| 2026-12-08 | Accesibilidad de la interfaz: spinner oculto en reposo, foco al cambiar de pantalla, paso actual y nombre traducido de la barra, errores por campo, movimiento reducido, mensaje `{last4}` sin sustituir, paso de confirmación antes de reservar, aviso al cancelar, vuelta al alias si ya está en uso, mensajes por campo y campo marcado a la vista, revisión de todos los campos, botones de 44 px y comprobación de zoom y móvil, botón «Accesibilidad» (texto, tema, contraste alto, animaciones), glosario en lenguaje claro; `ACCESIBILIDAD.md`; 32 pruebas (`tests/accessibility/`) | D1 (aportación de David) | **revisado por D1 el 2026-12-09: aceptado** |
| 2026-12-08 | Arreglos en ficheros de D1 acordados en el grupo: `holder_ref` de 8 caracteres (el seed fallaba al azar), año de nacimiento sin 2026 fijo (`schema.sql` y formulario), póliza con espacio en lugar de guion (`security.py`), alias comprobado al pulsar "Solicitar cita" (`booking.match`, test de D1 ajustado); 8 pruebas (`tests/test_robustness.py`, `tests/test_flow.py`) | D1 (aportación de David) | **revisado por D1 el 2026-12-09: aceptado** |
| 2026-12-09 | Vista móvil instalable: `manifest.webmanifest`, iconos, worker sin caché, `theme-color`, `viewport-fit=cover`, áreas seguras y tipos MIME en `web.py` | **D4 (aportación de D1)** en `app/static/**`, D1 en `web.py` | **revisado por D4 el 2026-12-09: aceptado con un cambio (orientación)** — se hizo directamente en `main`, saltándose la regla de rama del mismo día |
| 2026-12-13 | Guiones de la defensa: `contrib/D2-david.md` y `contrib/D4-david.md` | D2 y D4 | entregados |
| 2026-12-13 | Añadir la cita al calendario (`.ics` generado en el navegador, sin alias ni póliza) e imprimirla; cambiar de idioma redibuja huecos y cita sin perder el foco; 5 pruebas nuevas (`tests/accessibility/`, 39 en total; suite completa 187) | D4 | en sus ficheros |
| 2026-12-13 | Tres textos nuevos por idioma en `app/i18n` (`button.calendar`, `button.print`, `status.calendar`), sin cambiar ninguno existente | **D1 (aportación de D4)** | **pendiente de visto bueno de D1** — se hizo directamente en `main`, saltándose la regla de rama |
| 2026-12-14 | Integración de D3 en `main` (merge `--no-ff`, `9408ef9`): rama `d3-alexis` revisada; `contracts.check` 32/32, suite 207 pruebas, `seed --reset` y `--selftest` en verde; `contracts/` y ficheros de D1 sin tocar | D1 | revisión previa a la integración |
| 2026-12-13 | **Congelación de funcionalidad**: gate 32/32, 187 pruebas, `python tools/package.py --verify` en verde (el zip se extrae, siembra y pasa la suite). Entra lo que está en `main`; a partir de aquí sólo correcciones | D1 | D3 sigue sin entregas del responsable: la decisión de cobertura es el 12-15 |
| 2026-12-14 | Entrega de D3 (`D3HospitalDirectory`, tablas `d3_*`, 20 pruebas en `tests/scheduling/test_d3_rules.py`, docs y guion `contrib/D3-alexis.md`) | D3 | Gate 32/32 verde; 207 pruebas totales |

## Revisiones

Una aportación a un fichero que no es tuyo se anota en la tabla de arriba como
«aportación de X» y **no se considera aceptada hasta que el dueño del dominio la
revisa**. El revisor deja aquí el criterio, no sólo el visto bueno.

| Fecha | Revisor | Qué se revisó | Criterio y veredicto |
|---|---|---|---|
| 2026-12-09 | D1 | Aportación de David en ficheros de D1 (2026-12-08) | `python -m contracts.check` 32/32 verde; suite completa 154 pruebas OK; `seed.py --reset` estable en 20 ejecuciones; los cuatro arreglos corrigen defectos reales de D1 (año fijo en el `CHECK`, `holder_ref` con riesgo de falso positivo en el barrido de PII, póliza con espacio, alias tardío). **Aceptado** |
| 2026-12-09 | D1 | Accesibilidad de la interfaz (2026-12-08) | Sin cambios en `contracts/` ni en `tests/contracts/`; 32 pruebas estáticas nuevas; el paso de confirmación antes de reservar no altera el API (sigue siendo `POST /api/appointments`). **Aceptado**; se propone nombrar D4 (accesibilidad y móvil) con David al frente |
| 2026-12-09 | D4 | Vista móvil instalable (aportación de D1, 2026-12-09) | No toca `app.js` ni la estructura de la página; el *worker* no guarda nada y hay una prueba que lo impide; los márgenes del `body` son los de antes; la ruta `/icons/` sigue rechazando accesos fuera de `app/static`; 164 pruebas OK. Un cambio: el manifest fijaba `"orientation": "portrait-primary"`, que bloquea la app instalada en vertical e incumple WCAG 1.3.4 (AA); se quita, y dos pruebas nuevas en `tests/accessibility/` impiden que vuelva a fijarse la orientación o a bloquearse el zoom. **Aceptado con ese cambio** |

## Registro de sustituciones

Cuando un dominio pasa a estar implementado por su dueño, se anota aquí y en
`HANDOVER-D2.md` / `HANDOVER-D3.md`:

| Fecha | Dominio | Qué se sustituyó | Autor |
|---|---|---|---|
| 2026-11-29 | D2 | Implementación de referencia de `app/services/insurance/demo.py` sustituida por la de D2 (carencia, autorización por especialidad con caducidad, tablas `d2_*`, 23 pruebas propias, datos de demo) | David |
| 2026-12-14 | D3 | Implementación de referencia de `app/services/scheduling/demo.py` sustituida por la de D3 (duración por especialidad y huecos contiguos, capacidad `> 1`, bloqueos, `hold` persistente en `d3_hold`, reprogramación atómica, 20 pruebas propias) | Alexis |

---

## Criterio de "hecho" por dominio

Un dominio está hecho cuando **las tres** se cumplen:

1. `python -m contracts.check` sale en verde para ese dominio y sin *skips*;
2. su propietario puede explicar cada regla de negocio que ha escrito;
3. `HANDOVER-D2.md` / `HANDOVER-D3.md` refleja el estado real (incluidos los
   límites conocidos).

El punto 2 no es retórica: en la defensa se pregunta por el dominio que cada
uno firma en este documento.

---

## Nota sobre la implementación de referencia

La versión de referencia de D2 y D3 existe por una razón práctica: el flujo
completo (D+5) tiene que poder demostrarse aunque un dominio aún no esté
implementado. **No es la entrega de ese dominio**: cubre el camino feliz y los
códigos de error, y deja la profundidad de negocio marcada con `TODO(owner)`.

Si el dueño del dominio decide no usarla, se borra. Si decide usarla y
extenderla, se anota aquí como sustitución (con fecha y autor). Lo que no se
hace es presentarla como trabajo propio de quien no la escribió.

## Integración y empaquetado (D1, 2026-12-10 -> 2026-12-15)

Esta lista es el trabajo de integración del sistema: lo que no se ve en una
demostración de tres minutos pero decide si el proyecto se sostiene. Es de D1
porque cruza los tres dominios y porque alguien tiene que hacerla una vez.

| # | Comprobación | Cómo se verifica | Fecha |
|---|---|---|---|
| 1 | Concurrencia: dos peticiones por el último hueco, `hold` caducado, carrera cancelar/re reservar | pruebas nuevas en `tests/` | ✅ 12-09 |
| 2 | Retención de datos sobre datos reales, con rastro en auditoría | `python -m app --purge --dry-run` y `--purge` | ✅ 12-09 |
| 3 | Integridad de la traducción: ninguna clave ausente, ningún marcador desalineado entre es/en/zh | `tests/test_i18n.py` + recuento de claves | ✅ 12-09 |
| 4 | Regresión entre dominios: cambiar las reglas de D2 no rompe el flujo de D1 | `tests/test_cross_domain.py` (intercambia D2 y D3 por implementaciones alternativas) + gate | ✅ 12-09 |
| 5 | Empaquetado: `clone` limpio -> `seed --reset` -> `python -m app` -> flujo de cinco pasos | `tools/package.py --verify` (extrae y ejecuta el zip) | ✅ 12-09 |
| 6 | Ensayo cronometrado del guion de demo en los tres idiomas | dos pasadas, una de ellas en un móvil | 12-14 |

> Todo lo que aparezca fuera de esta lista durante la semana de integración se
> decide aquí, con el dueño del dominio correspondiente, antes de tocar nada.

## Seguimiento de D3

D3 quedó cubierto por la entrega de su responsable el 2026-12-14 (rama `d3-alexis`,
integrada en `main`). El escalón de cobertura no llegó a usarse; se conserva abajo
como historial de lo comprobado.

| Fecha | Comprobación | Resultado | Siguiente paso |
|---|---|---|---|
| 2026-12-10 | `git ls-remote --heads origin` | Sólo `main`. Sin rama `feat/d3-kyrz95`, ningún commit suyo en el historial | Mensaje 1-a-1 con la fecha límite del 13; si no hay respuesta, mensaje al grupo el 12 |
| 2026-12-12 | pendiente | — | Escalón: `search()` en verde |
| 2026-12-13 | pendiente | — | Congelación con la referencia como cobertura temporal |
| 2026-12-14 | `git ls-remote` → rama `d3-alexis` | Entrega de D3 (5 commits, 20 pruebas propias, gate 32/32) | Revisada, fusionada en `main` (`9408ef9`); el dominio sigue a nombre de Alexis |

> La regla del escalón final: **no se retira el dominio, se documenta qué método
> sigue con la referencia**. Así el proyecto no se cae y su autoría no se pierde.
