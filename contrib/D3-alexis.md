# D3 · Directorio de hospitales y franjas — Alexis

github: @Kyrz95
slug: D3
rol: buscar franjas por centro y especialidad y garantizar que una cita no se reserva dos veces

## Qué hice

- `app/services/scheduling/demo.py`: `D3HospitalDirectory` (reglas 2.0.0, `build(conn)`)
- Tablas propias `d3_hold`, `d3_specialty_rule`, `d3_slot_capacity`, `d3_block`
- Bloques contiguos (`d3_contiguous_booking`) y reprogramación atómica `reschedule()`
- `tests/scheduling/test_d3_rules.py`: 20 pruebas (duración, capacidad, bloqueos, hold)
- Documentación: `scheduling/README.md`, `HANDOVER-D3.md`, `PRIVACY.md`, `OWNERSHIP.md`

## Decisiones que tomé

- `d3_hold` en SQLite en vez de memoria → los `hold` sobreviven reinicios y conexiones
- Token aleatorio `HLD-XXXX-YYYYYY` sin 9 dígitos seguidos → evita falsos positivos PII
- `BEGIN IMMEDIATE` fuera y `SAVEPOINT` dentro de transacción → serializa sin romper D1
- Tablas `d3_*` creadas en `ensure_schema()` → compatibles con `schema.sql` y `seed.py`
- `reschedule()` fuera del contrato congelado v1.1 → atomicidad sin tocar `contracts/`

## Evidencia

- pruebas: `tests/scheduling/test_d3_rules.py` · 20 + 21 de contrato (`contracts.check`)
- comando propio: `python -m unittest tests.scheduling.test_d3_rules -v` (20 OK)
- contratos: `python -m contracts.check` → 32/32 verde (`D3 scheduling v1.1 OK`)
- suite completa: `python -m unittest discover -s tests -t .` → 215 pruebas OK
- documentación: `app/services/scheduling/README.md`, `HANDOVER-D3.md`, `PRIVACY.md`

## Qué defendería si me preguntan

- "¿Cómo evitas reservas dobles?" → `BEGIN IMMEDIATE` + `UPDATE ... WHERE taken = 0`
- "¿Por qué `d3_hold` no viola privacidad?" → sólo guarda token aleatorio, `slot_id` y TTL
- "¿Qué pasa si falla reprogramar?" → el rollback / `SAVEPOINT` conserva la cita previa
- "¿Qué pasa con capacidad > 1 y D1?" → `ux_appointment_active_slot` de D1 limita a 1/slot
- "¿Cómo evitas solapes?" → intervalo `[start, start+duración)` y bloques contiguos

## Qué no hice

- Orquestación, formulario y tabla `appointment` (`booking.py`, `schema.sql`): D1
- Reglas de elegibilidad de seguros (`app/services/insurance/**`): D2
- Interfaz accesible WCAG 2.1 AA y vista móvil (`app/static/**`): D4
- Contrato `contracts/scheduling_v1.py`: congelado en v1.1; no lo modifiqué
