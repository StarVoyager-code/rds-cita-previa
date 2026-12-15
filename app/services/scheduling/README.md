# D3 · Directorio de hospitales y franjas

* **Responsable:** Alexis
* **Contrato:** `contracts/scheduling_v1.py` v1.1 (congelado, sin cambios)
* **Reglas:** versión `2.0.0`
* **Código:** `app/services/scheduling/demo.py` (`build(conn)` → `D3HospitalDirectory`)

## Qué hace

D3 gestiona el catálogo de ciudades y especialidades (`catalog`), la búsqueda
de huecos disponibles filtrando aseguradoras rechazadas (`search`), la reserva en
dos fases (`hold` → `confirm` / `release`), la cancelación idempotente (`cancel`),
la reprogramación atómica (`reschedule`) y el estado de salud (`health`).

## Reglas de agenda implementadas

1. **Duración por especialidad y solapamiento (`d3_specialty_rule`, `d3_contiguous_booking`):**
   duraciones por defecto de 20/30/45 min según especialidad (20: Dermatología,
   Oftalmología, ORL, Urología; 30: Cardiología, Traumatología, Digestivo, etc.;
   45: Neurología, Rehabilitación, Genética Clínica). Si se configura
   `contiguous_slots > 1`, `search`/`hold`/`confirm`/`cancel` operan sobre todo
   el bloque contiguo y excluyen huecos que se solapen en el mismo centro y
   especialidad.
2. **Capacidad por franja (`d3_slot_capacity`):** por defecto 1 cita por hueco;
   con `set_slot_capacity(conn, slot_ref, capacity)` pueden coexistir varias
   consultas en paralelo hasta agotar `confirmed + active_holds == capacity`.
   `slot.taken` pasa a `1` solo al completarse la capacidad.
3. **Fechas y tramos bloqueados (`d3_block`):** festivos globales (`block_day`),
   cierres de hospital o bloqueos por especialidad (vacaciones, quirófano,
   mantenimiento con `block_range`). Se excluyen de `search()` y rechazan
   `hold()` con `SLOT_TAKEN`.
4. **Holds persistentes (`d3_hold`):** los `hold` se guardan en SQLite (solo
   `hold_ref` aleatorio, `slot_id`, `seq` y `expires_at`, sin datos personales).
   Sobreviven a reinicios y múltiples conexiones; `health()` informa los activos.
5. **Reprogramación atómica (`reschedule`):** libera un `hold` activo o cancela
   una franja confirmada y reserva el nuevo hueco en una sola transacción
   (`BEGIN IMMEDIATE` o `SAVEPOINT` si ya hay transacción abierta). Si el nuevo
   hueco falla, la transacción hace rollback y conserva el original.

## Datos de demo

```bash
python seed.py --reset        # carga también los datos de D3
```

`seed.py` llama a `demo_data.load()` dentro de su transacción, con la misma
fecha de referencia. El comando propio permite recargar o mover las fechas de
los casos D3 sin regenerar toda la base de datos:

```bash
python -m app.services.scheduling.demo_data --today 2026-12-16
```

No modifica los hospitales ni las franjas generadas por `seed.py`: añade
reglas de duración y franjas específicas para hacer visibles las reglas de D3.

| Regla | Caso cargado | Qué se ve |
|---|---|---|
| Duración y solapamiento | `Traumatología` (40 min) · `Hospital Simulado Alameda` (`+2d` 13:00 y 13:20) | Reservar o retener 13:00 oculta 13:20 de `search()` y rechaza `hold(13:20)` con `SLOT_TAKEN` |
| Capacidad paralela | `Endocrinología` · `Centro Médico Simulado Delta` (`+8d` 13:00, `capacity=2`) | Admite dos reservas paralelas antes de agotar la franja |
| Bloqueo por centro/especialidad | `Digestivo` · `Hospital Simulado Alameda` (`+4d` 13:00, `MAINTENANCE` 12:45-14:30) | Franja excluida de `search()` y rechazada en `hold()` |
| Festivo global | `Cardiología` · `Centro Médico Simulado Delta` (`+10d` 10:00, `HOLIDAY` todo el día) | Día completo bloqueado en todos los centros |

## Pruebas

```bash
python -m contracts.check                                  # "D3 scheduling OK" (21 casos)
python -m unittest tests.scheduling.test_d3_rules -v       # 28 pruebas propias
```

## Límites conocidos

* El contrato congelado `scheduling_v1.py` v1.1 no incluye `reschedule`, de modo
  que D1 sigue llamando a `cancel` + `book` salvo que se amplíe en un futuro v2.
* La tabla `appointment` de D1 tiene `ux_appointment_active_slot` (una cita
  confirmada por `slot_id`) y `db.verify_invariants()` comprueba relación 1:1 con
  `slot.taken`: la capacidad `> 1` y los bloques contiguos funcionan en D3, pero
  requerirían ajustar esas restricciones de D1 para cruzar `booking.book()`.
