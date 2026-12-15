# D1 · Orquestación, interfaz, privacidad e integración — Simón

github: @StarVoyager-code
slug: D1
rol: el flujo completo de punta a punta y las piezas que lo cruzan (datos, seguridad, idiomas, empaquetado)

## Qué hice

- `app/schema.sql` (6 tablas con restricciones, índices parciales, `CHECK`) y `app/db.py` (transacciones, invariantes, barrido de PII)
- `app/security.py`: HMAC-SHA256 de pólizas, tokens de acceso de 32 bytes, comparación en tiempo constante
- `app/services/booking.py`: el único módulo que conoce los dos dominios; hold + confirmación + cita + auditoría en una sola transacción
- `contracts/` (6 ficheros) + 32 casos de contrato + `contracts.check` como puerta de ensamblaje entre dominios
- `app/i18n.py` y los tres catálogos es/en/zh (62 claves); `app/retention.py`; `app/web.py` (HTTP sin dependencias); `tools/package.py`
- la suite completa (215 pruebas) incluye las propias de cada dominio; las mías cubren modelo, flujo, i18n, contratos, integración e instalabilidad

## Decisiones que tomé

- Los errores viajan como **código + parámetros**, nunca como frase → un idioma nuevo es un JSON, no un cambio en Python
- Póliza con **HMAC** y no un SHA-256 con sal fija → el espacio de números de póliza es pequeño y sin clave se revierte por diccionario
- La reclamación de un hueco es `UPDATE ... WHERE taken = 0` + `rowcount`, con `BEGIN IMMEDIATE` → la garantía está en la base, no en un `if`
- `slot.taken` es un espejo de "hay cita confirmada" y `verify_invariants()` lo comprueba en cada seed y en cada purga
- `audit_log` **sin** clave ajena al paciente, con `subject_ref` pseudónimo → el borrado no se lleva la trazabilidad
- Contratos versionados desde el primer día: D3 subió a **v1.1** cuando la orquestación descubrió que faltaban `cancel` y `catalog`
- Service worker **sin caché** a propósito → una página cacheada podría enseñar una cita que ya no existe
- El paquete se verifica **extrayéndolo y ejecutándolo** → "funciona" no es una afirmación, es una salida de consola

## Evidencia

- commits: 18 (incluye la revisión e integración de D2 y D3), +8259 / −52 líneas
- pruebas: `tests/` (15 ficheros propios) · 215 en total · 32 de contrato
- comandos: `python -m contracts.check` (32/32) · `python -m unittest discover -s tests -t .` (215) · `python tools/package.py --verify`
- documentación: `ARCHITECTURE.md`, `PRIVACY.md`, `HANDOVER.md`, `EQUIPO.md`, `OWNERSHIP.md`, `AGENDA.md`, `README.md`

## Qué defendería si me preguntan

- "¿Por qué HMAC y no SHA-256 con sal?" → la sal fija no protege de un diccionario offline; la clave vive fuera de la base (`data/.secret`)
- "¿Cómo impedís dos citas en el mismo hueco?" → índice único parcial + `UPDATE` condicional; el caso está en `tests/test_integration.py` con dos hilos reales
- "¿Borrar datos y conservar auditoría no es contradictorio?" → es la excepción del art. 17.3.b; se conserva un pseudónimo y se puede anonimizar del todo
- "¿Los tres dominios están de verdad desacoplados?" → `tests/test_cross_domain.py` cambia D2 y D3 por implementaciones alternativas y el flujo sigue igual
- "¿Por qué biblioteca estándar y no un framework?" → cero instalación, portable; el coste es escribir el router, y a cambio cada cabecera es auditable

## Qué no hice

- Las reglas de seguros (carencia, autorización con caducidad): D2, David
- La accesibilidad WCAG 2.1 AA y la interfaz móvil: D4, David
- El dominio de hospitales y franjas: D3, entregado por Alexis el 2026-12-14; lo revisé y lo integré
- App nativa / APK: fuera de alcance, razonado en `HANDOVER.md` §5.1
- `hold` persistente, capacidad por franja y bloqueos de agenda: límites declarados, no silencios
