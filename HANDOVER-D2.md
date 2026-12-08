# HANDOVER · Dominio D2 — Verificación de seguros

> Léelo en 5 minutos, arranca en 30. Si algo de aquí no cuadra con el código,
> gana el código y avísame.

## 1. Qué es tuyo

* El paquete `app/services/insurance/` (tu código, tu estilo, tus tests).
* La tabla `policy`.
* Los **11 casos de contrato** de `tests/contracts/test_insurance_contract.py`.
  Ese fichero es la especificación: no se edita para que pase tu código; se
  escribe código para que pase ese fichero.

## 2. Qué ya está hecho (y no tienes que repetir)

* Modelo de datos y restricciones (`app/schema.sql`).
* El número de póliza **nunca** se guarda en claro: D1 calcula un HMAC-SHA256 y
  te pasa el digest. Tú no ves números de póliza, sólo hashes. Esa frontera es
  deliberada: si algo falla, se ve en un sitio.
* `seed.py` ya genera 6 pólizas ficticias con los casos que necesitas
  (activa, caducada, suspendida, con autorización, cobertura estrecha).
* El contrato: `contracts/insurance_v1.py` (tipos, semántica y mapeo HTTP
  reservado).
* El registro de implementaciones: `contracts/implementations.py`.

## 3. Qué te toca a ti

1. **Implementar la interfaz** `InsuranceProvider` (dos métodos: `verify`,
   `health`) en un módulo propio, por ejemplo `app/services/insurance/demo.py`:

   ```python
   def build(conn):          # convención: recibe la conexión, no la abre
       return MiImplementacion(conn)
   ```

   Y apuntar el registro sin tocar código ajeno:

   ```
   RDS_IMPL_INSURANCE=app.services.insurance.demo:build
   ```

2. **Decidir las reglas de elegibilidad.** Las mínimas están en el contrato.
   Las que puedes añadir y que harían el dominio más real:
   * periodo de carencia (la póliza existe pero aún no cubre);
   * copago por especialidad;
   * red de proveedores concertados;
   * autorización válida con caducidad (hoy es un booleano sin fecha).

   Si añades una regla, añade su caso en tu propio test y anótala en tu
   `README` de dominio. Regla nueva sin test = regla que se romperá en la demo.

3. **Poner el contrato en verde**:

   ```bash
   python -m contracts.check            # debe salir "D2 insurance OK"
   ```

## 4. Reglas de la casa

| Regla | Por qué |
|---|---|
| No escribas en `patient`, `appointment`, `audit_log` | Son de D1; la auditoría registra *sus* decisiones |
| Devuelve códigos, no frases | La interfaz está en 3 idiomas; el texto vive en `app/i18n/*.json` |
| `verify` es determinista | Sin relojes ni aleatoriedad: la demo se repite igual |
| Nada de dependencias externas | El proyecto corre con la biblioteca estándar (`requirements.txt`) |
| Rechazo ≠ excepción | Una póliza no válida es una respuesta normal (`ok=False` + `reason`) |

## 5. Mapa rápido del flujo

```
D1 hashea el número  ->  EligibilityRequest(policy_hash, specialty)
                              |
                              v
                        TU verify()
                              |
                              v
              EligibilityResult(ok, provider, coverage,
                                requires_authorization, reason, ruleset_version)
                              |
                              v
        D1 decide: continúa / muestra AUTH_REQUIRED / muestra POLICY_NOT_ACTIVE
```

## 6. Preguntas que ya me han hecho

**¿Por qué un hash y no el número?** Porque el espacio de números de póliza es
pequeño y un SHA-256 sin clave se revierte por diccionario. HMAC con clave fuera
de la base de datos lo impide. Si recibes algo que no son 64 hex, es un error
de programación: lanza `DomainError("VALIDATION_ERROR")`.

**¿Puedo guardar el número para "depurar"?** No. `seed.py` falla a propósito si
detecta un número en claro en el fichero SQLite, y hay un test que lo comprueba.

**¿Y si mi implementación necesita más tablas?** Añádelas en tu propio módulo
(`CREATE TABLE IF NOT EXISTS` al construir), nómbralas `d2_*`, y anótalas en
`PRIVACY.md` (minimización: sólo lo imprescindible).

## 7. Estado actual y fecha

* Contrato: **v1.0**, congelado desde 2026-11-25 (sin cambios).
* Implementación: **propia de D2** desde 2026-11-29, en
  `app/services/insurance/demo.py`; sustituye a la de referencia (anotado en
  `OWNERSHIP.md`). Reglas `2.0.0`: las mínimas del contrato más **carencia** y
  **autorización por especialidad con caducidad**, con el orden de
  comprobación justificado en `app/services/insurance/README.md`.
* Tablas propias: `d2_settings`, `d2_waiting_period`, `d2_authorization`
  (documentadas en `PRIVACY.md`).
* Pruebas: 11 casos de contrato en verde + 23 propios en `tests/insurance/`.
* Datos de demo: los carga `python seed.py --reset` (D1 conectó el seed el
  2026-12-02); `python -m app.services.insurance.demo_data --today …` sólo
  hace falta para cambiar la fecha de evaluación.
* Límites conocidos: sin copago ni red de proveedores; fecha de evaluación
  única (no la fecha de la cita); carencia de póliza entera, no por
  especialidad.
