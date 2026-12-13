# D4 · Accesibilidad y móvil — David

github: @davidpill47
slug: D4
rol: que cualquier paciente pueda usar la interfaz: idioma, teclado, lector, zoom y móvil

## Qué hice

- Revisión antes de reservar, errores por campo, aviso al cancelar, calendario e impresión
- Botón Accesibilidad: texto al 125/150 %, tema, contraste alto (≥7:1) y menos animaciones
- Glosario de 6 términos en lenguaje claro, en un desplegable al final, en es/en/zh
- Botones de 44 px como mínimo, tamaños en `rem` y foco al título al cambiar de pantalla
- Revisé el instalable mínimo de D1 y quité el bloqueo de orientación (WCAG 1.3.4)

## Decisiones que tomé

- Panel propio y no un widget externo → la CSP sólo admite scripts del propio servidor
- Elegir hueco no reserva: hay pantalla de revisión → WCAG 3.3.4 sin cambiar el API
- Glosario cerrado y siempre al final → el mismo sitio en todas las pantallas (WCAG 3.2.6)
- El `.ics` se crea en el navegador, sin alias ni póliza → no pasa por el servidor
- Demo móvil en la vista del navegador → la PWA completa pedía HTTPS; queda a futuro

## Evidencia

- commits: `ecbc847` `034c930` `4770e90` `1d4aeb2` + 5 de docs (`82acda1`…`53b3c47`)
- pruebas: `tests/accessibility/test_static_a11y.py` · 39
- comando: `python -m unittest tests.accessibility.test_static_a11y -v`
- documentación: `ACCESIBILIDAD.md` (criterio a criterio, cómo se comprobó y límites)
- además: 4 arreglos en ficheros de D1 (`2353da1`), aceptados por D1 el 2026-12-09

## Qué defendería si me preguntan

- "¿Cumple WCAG sin usuarios reales?" → AA criterio a criterio en `ACCESIBILIDAD.md` §1
- "¿Por qué no un plugin de accesibilidad?" → tapa sin arreglar, y la CSP no lo carga
- "¿Qué parte del móvil es tuya?" → la vista (44 px, 320 px); el manifest es de D1
- "¿Se ve bien en el móvil?" → 6 pantallas × 3 anchos medidos (`ACCESIBILIDAD.md` §4)
- "¿Qué arreglaste en D1?" → seed que fallaba, año 2026 fijo, póliza con espacio, alias

## Qué no hice

- Manifest, iconos y *service worker*: los implementó D1; yo los revisé (`EQUIPO.md` §2b)
- PWA completa (caché, pantalla de instalación propia, sin conexión): trabajo futuro
- Auditoría con axe y prueba con personas usuarias; NVDA y JAWS sin probar
- Lectura en voz alta de los mensajes: trabajo futuro (depende de las voces del equipo)
