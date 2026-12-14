# PRIVACY · Protección de datos en el prototipo RDS

> Versión: **borrador D+2**. Se cierra en D+12 (ver `BRIEF.md` §11).
> Ámbito: prototipo docente. **No se usa ningún dato personal real**: todos los
> pacientes, pólizas, hospitales y aseguradoras son ficticios.

Este documento responde a las cuatro preguntas del enunciado —qué se guarda,
por qué, cuánto tiempo y cómo se borra— y las ancla en el Reglamento (UE)
2016/679 (**RGPD**) y en la Ley Orgánica 3/2018 (**LOPDGDD**).

---

## 1. Qué se guarda, y por qué

### 1.1 `patient` — identidad seudónima

| Campo | Para qué | Necesidad |
|---|---|---|
| `id` | Clave interna | Imprescindible para relacionar citas |
| `alias` | Nombre visible en la interfaz | Sustituye al nombre real (seudonimización) |
| `birth_year` | Adecuación de la cita (edad aproximada) | Sólo año: no permite identificar por sí solo |
| `city` | Filtrar hospitales por ciudad | Preferencia declarada por el paciente |
| `insurance_id_hash` | Verificar la póliza sin guardarla | HMAC-SHA256 con clave externa a la BD |
| `insurance_last4` | Mostrar "póliza ····1001" al paciente | 4 caracteres: utilidad sin revelar el número |
| `access_token_hash` | Que el paciente vea sólo sus citas | SHA-256 de un token de 32 bytes |
| `created_at` | Plazo de conservación | Control del art. 5.1.e RGPD |

**Campos que exceden la tabla mínima del enunciado.** El enunciado pide
justificar cualquier campo adicional en este documento:

* `insurance_id_hash` sustituye al `insurance_id` en claro: mismo fin, menos
  riesgo. Es la única forma de verificar y, a la vez, no almacenar el dato.
* `insurance_last4` (4 caracteres del número de póliza) se conserva porque el
  paciente necesita reconocer su propia póliza en pantalla. Reduce el dato a
  una fracción no identificativa; el número completo nunca se persiste.
* `access_token_hash` materializa el principio de "el paciente sólo ve sus
  propios datos" (§4 del enunciado). Sin él, cualquier visitante podría leer
  citas ajenas. Se guarda hasheado y es aleatorio, no derivable del paciente.
* `created_at` es necesario para poder aplicar la limitación del plazo de
  conservación (§3 de este documento): sin fecha de alta no hay borrado
  programable.

### 1.2 El resto de tablas

| Tabla | Dato | Nota de minimización |
|---|---|---|
| `policy` | `policy_hash`, `provider`, `status`, `coverage`, `requires_authorization`, `holder_ref` | Registro de la **aseguradora simulada**, no del paciente. `holder_ref` es un pseudónimo derivado del HMAC, nunca el número de póliza. `patient_id` es anulable: el vínculo se rompe al ejercer el borrado. |
| `d2_settings` | `key`, `value` | Configuración de D2: sólo la fecha de evaluación de las reglas. Ningún dato de paciente. |
| `d2_waiting_period` | `policy_hash`, `covered_from` | Carencia de la póliza **simulada**. La clave es el mismo HMAC de `policy`; las filas se borran en cascada con la póliza. |
| `d2_authorization` | `policy_hash`, `specialty`, `valid_until` | Autorizaciones de la aseguradora simulada. `specialty` revela salud de forma indirecta (§5): va ligada a la póliza, no al paciente, y al ejercer el borrado se rompe el vínculo `policy.patient_id`. |
| `hospital` | `name`, `city`, `specialties`, `accepted_providers` | Datos de centros **ficticios**, no personales |
| `slot` | `hospital_id`, `specialty`, `start_at`, `taken` | Disponibilidad. **`specialty` es el único dato sensible indirecto**: ver §5 |
| `d3_hold` | `hold_ref`, `slot_id`, `seq`, `expires_at` | Bloqueos temporales persistentes de D3. `hold_ref` es un token aleatorio sin ningún identificador de paciente ni póliza |
| `d3_specialty_rule` | `specialty`, `duration_minutes`, `contiguous_slots`, `slot_step_minutes` | Reglas de duración y bloques contiguos por especialidad (configuración de agenda, sin datos de paciente) |
| `d3_slot_capacity` | `slot_id`, `capacity`, `confirmed` | Contadores numéricos de consultas paralelas por franja, sin datos personales |
| `d3_block` | `hospital_id`, `specialty`, `start_at`, `end_at`, `reason` | Festivos, vacaciones y bloqueos de quirófano de centros ficticios |
| `d3_contiguous_booking` | `primary_slot_id`, `member_slot_id` | Relación estructural entre franjas contiguas de una misma reserva, sin datos de paciente |
| `appointment` | `patient_id`, `slot_id`, `status`, `confirmation_code`, fechas | La cita en sí; el código de confirmación es aleatorio y no contiene información del paciente |
| `audit_log` | `ts`, `actor`, `action`, `target`, `detail`, `subject_ref` | `subject_ref` es `"patient:7"`, un seudónimo. No hay FK: el registro sobrevive al borrado (§4) |

---

## 2. Qué **no** se guarda nunca

La tabla `patient` no tiene columna para ello, y el esquema lo hace imposible
sin migración explícita:

* nombre y apellidos reales,
* dirección postal,
* teléfono,
* correo electrónico,
* DNI / NIE / número de la Seguridad Social,
* fecha de nacimiento completa (sólo el año),
* datos clínicos, diagnóstico, historial o resultados,
* datos de pago.

Comprobación automatizada:

```
python -m unittest tests.test_data_model -v     # 12 pruebas
```

La prueba `test_patient_table_has_no_personal_identifier_columns` falla si
alguien añade una columna de identificación directa. `db.pii_report()` rastrea
además los valores almacenados buscando correos, teléfonos, DNI y direcciones;
`seed.py` aborta si encuentra un número de póliza en claro dentro del fichero
SQLite.

---

## 3. Cuánto tiempo se conserva

Valores de la demo (configurables en un despliegue real):

| Dato | Plazo | Fundamento |
|---|---|---|
| Cita `CONFIRMED` | hasta 6 meses después de la fecha de la cita | Atención de reclamaciones posteriores |
| Cita `CANCELLED` | 30 días | Trazabilidad mínima de la cancelación |
| Paciente sin cita vigente | 12 meses desde `created_at` | Inactividad |
| `audit_log` | 12 meses, ya seudonimizado | Art. 30 RGPD (registro de actividades) |
| Copia de seguridad | no aplica en la demo (no hay backups) | — |

Mecanismo implementado en `app/retention.py` y ejecutable en cualquier momento:

```bash
python -m app --purge --dry-run   # informa de lo que borraría, sin escribir
python -m app --purge             # aplica los plazos
```

La purga libera las franjas a través del contrato de D3 (no escribe `slot` por su
cuenta), deja una entrada `RETENTION_PURGED` en el registro de auditoría con el
recuento de filas afectadas, y es idempotente: ejecutarla dos veces seguidas no
borra nada la segunda vez. Los plazos están cubiertos por pruebas
(`tests/test_retention.py`), de modo que "limitación del plazo" no es una frase
en un documento sino un comando que se puede ejecutar y verificar.

---

## 4. Cómo se borra (derecho de supresión, art. 17 RGPD)

Interfaz: `DELETE /api/patients/<id>` con el token de acceso del paciente
(`[D+9]`). Todo ocurre en una sola transacción:

1. Las citas del paciente se marcan `CANCELLED` y sus franjas vuelven a
   `taken = 0` (quedan disponibles para otros pacientes).
2. `appointment` cae por `ON DELETE CASCADE`.
3. `policy.patient_id` pasa a `NULL`: la aseguradora simulada conserva su
   registro histórico, pero deja de estar vinculado a la persona.
4. Se elimina la fila de `patient`, con su `insurance_id_hash`,
   `insurance_last4` y `access_token_hash`.
5. Se escribe `PATIENT_DELETED` en `audit_log`, **conservando** el resto de
   entradas con `subject_ref = "patient:7"`.

**Qué queda después del borrado, y por qué es aceptable:**

| Resto | ¿Es dato personal? | Razón |
|---|---|---|
| `audit_log.subject_ref = "patient:7"` | No identificable por sí solo | Obligación de trazabilidad (art. 5.2 y 30 RGPD): hay que poder demostrar que se borró |
| `policy` con `patient_id = NULL` | Seudónimo sin vínculo | Registro propio de la aseguradora simulada |
| Un `slot` liberado | No | Sólo disponibilidad horaria |

Se documenta explícitamente que el registro de auditoría **no se borra**: es la
excepción legítima que exige el propio RGPD (art. 17.3.b y 5.2). Si un tribunal
exigiera el borrado total, la clave está en `subject_ref` y puede anonimizarse
por completo sustituyéndolo por `"redacted"`.

---

## 5. Riesgo específico: la especialidad revela salud

`slot.specialty` y la cita asociada permiten inferir una condición de salud
("Cardiología", "Genética Clínica"). En términos del art. 9 RGPD, eso acerca el
tratamiento a la **categoría especial de datos**. Mitigaciones aplicadas:

* el paciente es seudónimo: la especialidad no es atribuible a una persona
  identificada sin el token;
* no se almacena motivo de consulta, diagnóstico ni informe alguno;
* no se registra la especialidad en `audit_log.detail` cuando no es necesario;
* el prototipo no está expuesto a la red (`127.0.0.1`) y no trata datos reales.

Se declara como limitación consciente, no como descuido: un sistema real
requiere base jurídica del art. 9.2 (asistencia sanitaria) y un análisis de
impacto (art. 35 RGPD). Fuera del alcance de una demo docente, y así consta en
`HANDOVER.md`.

---

## 6. Correspondencia con RGPD y LOPDGDD

| Requisito | Artículo | Dónde se cumple en este proyecto |
|---|---|---|
| Minimización | RGPD 5.1.c | Esquema sin columnas de identificación directa; `birth_year` en lugar de fecha completa |
| Limitación de la finalidad | RGPD 5.1.b | Los datos sólo alimentan el flujo de cita; `audit_log` documenta cada uso |
| Limitación del plazo | RGPD 5.1.e | Plazos de §3 y purga programada |
| Integridad y confidencialidad | RGPD 5.1.f, 32 | HMAC de pólizas, tokens hasheados, `127.0.0.1`, restricciones `UNIQUE` como defensa en profundidad |
| Protección desde el diseño | RGPD 25 | El modelo de datos **no puede** almacenar un nombre: la privacidad es estructural, no una directiva de estilo |
| Información al interesado | RGPD 13 | Este documento; en la interfaz, aviso de datos ficticios |
| Derecho de acceso | RGPD 15 | `GET /api/appointments` con token: el paciente ve lo suyo |
| Derecho de supresión | RGPD 17 | `DELETE /api/patients/<id>` (§4) |
| Registro de actividades | RGPD 30 | `audit_log` (quién, cuándo, qué) |
| Confidencialidad del personal | LOPDGDD art. 5 | Roles paciente/admin; el admin ve el registro de auditoría, no datos clínicos |
| Datos de salud | RGPD 9 | Tratados aquí sólo de forma indirecta y seudónima; riesgo declarado en §5 |

---

## 7. Limitaciones declaradas

* No hay autenticación real de paciente (token de un solo uso, sin recuperación).
* No hay cifrado en reposo: la base SQLite está en claro; lo que se elimina es
  el dato identificativo, no el fichero. Un despliegue real usaría cifrado de
  disco y control de acceso al sistema de ficheros.
* No se implementa portabilidad (art. 20) ni oposición (art. 21): no aplican a
  un prototipo sin datos reales.
* El servidor dice si un alias ya está en uso al pulsar «Solicitar cita», así que
  alguien podría probar alias para saber si existen. Ya ocurría antes al
  confirmar la cita; el alias es un seudónimo y no identifica a nadie por sí
  solo. Un sistema real lo evitaría con cuentas autenticadas.
* La clave HMAC vive en `data/.secret`: quien tenga el proyecto **y** la clave
  puede verificar números de póliza. Es el compromiso habitual entre
  verificabilidad y secreto, y está documentado en `ARCHITECTURE.md` §8.
