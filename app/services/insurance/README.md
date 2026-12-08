# D2 · Verificación de seguros

* **Responsable:** David (`@davidpill47`)
* **Contrato:** `contracts/insurance_v1.py` v1.0 (congelado, sin cambios)
* **Reglas:** versión `2.0.0` (se devuelve en cada respuesta y queda en la auditoría)
* **Código:** `app/services/insurance/demo.py` (el registro de implementaciones ya apunta a este fichero)

## Qué hace

D1 recibe el número de póliza, calcula su HMAC y pregunta a D2:
`EligibilityRequest(policy_hash, specialty)`. D2 responde con
`EligibilityResult`: si se puede pedir cita para esa especialidad ahora mismo
y, si no, el código del motivo. D2 nunca ve el número de póliza ni devuelve
frases: sólo códigos, que la interfaz traduce a los tres idiomas.

## Reglas, en el orden en que se comprueban

| # | Comprobación | Resultado |
|---|---|---|
| 1 | El hash no tiene 64 caracteres hexadecimales | `DomainError("VALIDATION_ERROR")` (error de programación, no de usuario) |
| 2 | La aseguradora no conoce la póliza | `UNKNOWN_POLICY` |
| 3 | Póliza caducada o suspendida | `POLICY_NOT_ACTIVE` |
| 4 | **Carencia**: la póliza existe pero aún no cubre | `POLICY_NOT_ACTIVE` |
| 5 | La especialidad no está en la cobertura | `SPECIALTY_NOT_COVERED` |
| 6 | **Autorización**: la póliza la exige y no hay una vigente *para esta especialidad* | `AUTH_REQUIRED` |
| 7 | Todo lo anterior se cumple | `ok=True` |

**Por qué este orden.** Al paciente se le dice primero el problema más grande.
Si la póliza no está en vigor (3, 4), la cobertura da igual. Y la cobertura va
antes que la autorización (5 antes que 6) porque pedir una autorización para
algo que la póliza no cubre manda al paciente a hacer un trámite inútil. La
implementación de referencia lo hacía al revés.

**Carencia.** Es el periodo inicial en el que una póliza contratada todavía no
cubre. Se aplica a la póliza entera y se responde con `POLICY_NOT_ACTIVE`
("tu póliza no está en vigor"), que es exactamente lo que le pasa al paciente.
El primer día cubierto ya cuenta como cubierto.

**Autorización por especialidad con caducidad.** Antes era un booleano: una
póliza con autorización requerida no podía pedir cita nunca. Ahora una
autorización vale para una especialidad concreta y hasta una fecha (ese día
incluido). Con una autorización vigente la respuesta es `ok=True` y
`requires_authorization=True`: el campo sigue describiendo la póliza ("necesita
autorización") y `ok` dice que no queda nada pendiente.

## Fecha de evaluación (determinismo)

El contrato exige que `verify` sea determinista: sin reloj ni aleatoriedad,
para que la demo se repita igual. Las reglas 4 y 6 comparan fechas, así que no
usan la fecha del sistema: usan la **fecha de evaluación** guardada en
`d2_settings` (clave `as_of`). Es un dato, igual que `ruleset_version`.

Si falta esa fecha, las dos reglas dan la respuesta prudente (sigue en
carencia, la autorización no vale). Una póliza sin filas en las tablas `d2_*`
no necesita fecha y se comporta como fija el contrato mínimo: por eso los 11
casos congelados siguen en verde.

## Tablas propias

Se crean al construir la implementación (`CREATE TABLE IF NOT EXISTS`) y están
documentadas en `PRIVACY.md`.

| Tabla | Columnas | Nota |
|---|---|---|
| `d2_settings` | `key`, `value` | Guarda la fecha de evaluación |
| `d2_waiting_period` | `policy_hash`, `covered_from` | Una fila por póliza en carencia |
| `d2_authorization` | `policy_hash`, `specialty`, `valid_until` | Una fila por póliza y especialidad |

Las fechas tienen una restricción `CHECK` de formato `AAAA-MM-DD`, y las filas
se borran en cascada si se borra la póliza.

## Datos de demo

```bash
python seed.py --reset        # carga también los datos de D2 (desde el 2026-12-02)
```

`seed.py` llama a `demo_data.load()` dentro de su transacción, con la misma
fecha de referencia. El comando propio sigue sirviendo para mover la fecha de
evaluación sin regenerar nada:

```bash
python -m app.services.insurance.demo_data --today 2026-12-16
```

No modifica ninguna póliza de `seed.py`: el guion de demo general sigue igual.

| Póliza | Especialidad | Qué se ve |
|---|---|---|
| `ALFA-1003` (nueva) | cualquiera | "Tu póliza no está en vigor": carencia hasta dentro de 30 días |
| `BETA-2001` | Dermatología | Cita normal: autorización vigente 90 días |
| `BETA-2001` | Traumatología | Pide autorización: la que tenía caducó ayer |
| `BETA-2001` | Cardiología | Pide autorización: no tiene ninguna |

## Pruebas

```bash
python -m contracts.check                                  # "D2 insurance OK"
python -m unittest tests.insurance.test_d2_rules -v        # 23 pruebas propias
```

Cubren cada regla, los límites de fecha, el orden de comprobación, el
determinismo, el esquema y los datos de demo (incluido que no se guarda
ningún número de póliza en claro).

## Decisiones y límites conocidos

* **Copago por especialidad y red de proveedores:** no implementados. El
  resultado del contrato no tiene campo para el copago (habría que subir de
  versión un contrato congelado y cambiar la interfaz de D1), y la aceptación
  de aseguradoras por hospital ya la resuelve D3.
* **La fecha de evaluación es única** para todo el sistema. En un sistema real
  la fecha de la cita viajaría en la petición; eso es un contrato v2.
* **La carencia es de la póliza entera.** Por especialidad haría falta un
  código de error nuevo, porque `SPECIALTY_NOT_COVERED` mostraría la cobertura
  y confundiría al paciente.
* **Los datos de demo dependen de `seed.py`:** `demo_data.load()` necesita las
  pólizas que crea el seed (por eso no abre transacción: se ejecuta dentro de
  la suya).
