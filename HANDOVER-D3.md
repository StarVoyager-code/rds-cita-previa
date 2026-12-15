# HANDOVER · Dominio D3 — Directorio de hospitales y franjas

> Léelo en 5 minutos, arranca en 30. Si algo de aquí no cuadra con el código,
> gana el código y avísame.

## 1. Qué es tuyo

* El paquete `app/services/scheduling/` (tu código, tus tests).
* Las tablas `hospital` y `slot`. **Nadie más escribe en ellas**: ni D1 ni D2.
  Esa exclusividad es lo que convierte "no se puede reservar dos veces la misma
  franja" en una propiedad de un módulo y no en una esperanza repartida.
* Los **21 casos de contrato** de `tests/contracts/test_scheduling_contract.py`.

## 2. Qué ya está hecho

* Esquema con `UNIQUE(hospital_id, specialty, start_at)` y el índice parcial
  `ux_appointment_active_slot`: la base de datos ya impide duplicados, tú
  aportas la capa de negocio encima.
* `seed.py` genera 8 hospitales ficticios y ~197 franjas en 5 ciudades, más un
  hospital que **sólo** trabaja con una aseguradora y que es el único que ofrece
  Rehabilitación (así el rechazo es reproducible: no hay alternativa en la ciudad)
  y una especialidad con huecos únicamente a 11-13 días (para demostrar "sin
  disponibilidad").
* Contrato `contracts/scheduling_v1.py` y registro de implementaciones.

## 3. Qué te toca a ti

1. **Implementar `HospitalDirectory`**: `search`, `hold`, `confirm`, `release`,
   `health`. Convención de construcción:

   ```python
   def build(conn):          # recibe la conexión, no la abre
       return MiImplementacion(conn)
   ```

   ```
   RDS_IMPL_SCHEDULING=app.services.scheduling.demo:build
   ```

2. **Decidir las reglas de agenda.** El contrato fija lo mínimo; aquí está el
   jugo del dominio:
   * duración por especialidad (20/30/45 min) y huecos contiguos;
   * capacidad por franja (hoy 1 cita por franja; ¿y si fuesen 3 consultas en
     paralelo con 3 médicos?);
   * franjas bloqueadas (vacaciones, festivos, quirófano);
   * `hold` persistente o en memoria (si es en memoria, dilo en `health()`);
   * reprogramar = liberar + reservar en una sola transacción.

3. **Poner el contrato en verde**:

   ```bash
   python -m contracts.check            # debe salir "D3 scheduling OK"
   ```

## 4. Reglas de la casa

| Regla | Por qué |
|---|---|
| La reclamación de una franja va en `BEGIN IMMEDIATE` con `rowcount` | Dos peticiones simultáneas deben serializarse, no competir |
| `release` es idempotente | Cancelar dos veces (doble clic, reintento de red) no es un error |
| `hold` caducado libera la franja | Una franja no puede quedarse secuestrada por un `hold` olvidado |
| Rechazo de aseguradora ≠ lista vacía | Hay que devolver los nombres en `refused_hospitals`: el mensaje al paciente es distinto |
| Nada de dependencias externas | Biblioteca estándar |

## 5. Mapa rápido

```
SlotQuery(specialty, city, window, insurer_provider)
     |
     v   search()
SearchResult(candidates[], refused_hospitals[])
     |
     v   hold(slot_ref, ttl)      -> Hold(hold_ref, expires_at)   [SLOT_TAKEN]
     v   confirm(hold_ref)        -> Reservation(...)             [HOLD_EXPIRED]
     v   release(hold_ref)        -> nada (idempotente)
```

## 6. Preguntas que ya me han hecho

**¿Por qué dos fases y no un `book()`?** Porque entre "el paciente ve el hueco"
y "pulsa confirmar" pasan segundos y otro puede ganarlo. Con `hold`, el que
pierde se entera **antes** de que se guarden datos personales.

**¿Dónde guardo los holds?** En la implementación entregada viven en
`d3_hold` (SQLite): sobreviven a un reinicio y a una conexión nueva, y su
caducidad se evalúa al consultarlos. La referencia que había antes los tenía en
memoria; ése ya no es el comportamiento vigente. Cualquier tabla nueva, como
`d3_hold`, se anota en `PRIVACY.md` (sólo referencia aleatoria, ningún
identificador de paciente).

**¿Puedo cambiar el esquema de `slot`?** Sí, con una condición: los campos que
el contrato devuelve (`slot_ref`, `hospital_name`, `city`, `specialty`,
`start_at`) tienen que seguir existiendo. Si necesitas más, añade.

## 7. Estado actual y fecha

* Contrato: **v1.1** (2026-11-25, congelado). Añade `cancel(slot_ref)` y
  `catalog()` respecto a v1.0.
* Implementación: **propia de D3** (2026-12-14, Alexis) en
  `app/services/scheduling/demo.py` (`D3HospitalDirectory`, reglas `2.0.0`);
  sustituye a la de referencia (anotado en `OWNERSHIP.md`).
* Reglas implementadas sobre el contrato:
  * **Duración por especialidad (20/30/45 min) y bloques contiguos** (`d3_specialty_rule`, `d3_contiguous_booking`).
  * **Capacidad `> 1` por franja** (`d3_slot_capacity`).
  * **Bloqueos por festivos, vacaciones o quirófano** (`d3_block`).
  * **`hold` persistente en SQLite** (`d3_hold`, sin PII; documentado en `PRIVACY.md`).
  * **Reprogramación atómica** `reschedule(old_ref, new_slot_ref, ttl_seconds)` con `BEGIN IMMEDIATE` / `SAVEPOINT`.
* Pruebas: **21 casos de contrato** en verde (`tests/contracts/test_scheduling_contract.py`)
  + **28 pruebas propias** en `tests/scheduling/test_d3_rules.py`.
* Datos de demo: `app/services/scheduling/demo_data.py`, invocado por
  `python seed.py --reset` (y ejecutable aparte con
  `python -m app.services.scheduling.demo_data --today …`). Carga reglas de
  duración (con solapamiento), una franja de capacidad paralela, un bloqueo por
  mantenimiento y un festivo global (detalle en `app/services/scheduling/README.md`).
* Límites conocidos:
  * `reschedule()` vive en `D3HospitalDirectory` sin alterar el contrato congelado v1.1.
  * `appointment` (`ux_appointment_active_slot`) y `db.verify_invariants()` de D1
    asumen 1 cita confirmada por `slot_id`: usar capacidad `> 1` o bloques contiguos
    a través de `booking.book()` requeriría migrar el esquema/invariante de D1.
