# ARCHITECTURE · RDS medical appointment prototype

> Estado: **D+5** - modelo de datos, seed determinista, tres dominios
> ensamblados (contratos D2 v1.0 / D3 v1.1), interfaz en tres idiomas y flujo
> completo funcionando. `python -m contracts.check` en verde.

---

## 1. En una frase

Un único formulario de admisión dispara una cadena
`verificación de seguro → emparejamiento de hospital y franja → confirmación`,
ejecutada íntegramente en local contra datos ficticios.

---

## 2. Capas

```
┌──────────────────────────────────────────────────────────────┐
│ Navegador                                                    │
│   app/static/index.html + app.js + style.css                 │
│   (una sola página, formulario único, pasos 1→5)             │
└───────────────────────────┬──────────────────────────────────┘
                            │ fetch JSON  (HTTP/1.1, loopback)
┌───────────────────────────▼──────────────────────────────────┐
│ app/web.py           [D+3]                                   │
│   enrutado · validación de entrada · control de acceso       │
│   (paciente sólo ve lo suyo, admin ve el registro de auditoría)│
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────────┐
│ app/services/        capa de negocio, sin HTTP ni SQL directo │
│   booking.py  [D+3]  orquesta el flujo completo              │
│   insurance.py[D+3]  PROVEEDOR SIMULADO (interfaz sustituible)│
│   hospital.py [D+3]  catálogo + búsqueda de franjas          │
│   audit.py    (ya existe como app/audit.py)                  │
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────────┐
│ app/db.py      conexión · PRAGMAs · esquema · invariantes    │
│ app/config.py  rutas · host/puerto · secreto HMAC            │
│ app/security.py normalización · HMAC · tokens de acceso      │
└───────────────────────────┬──────────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────────┐
│ data/rds.sqlite   (desechable: se reconstruye con seed.py)   │
│ data/.secret      clave HMAC, fuera de la base de datos       │
└──────────────────────────────────────────────────────────────┘
```

Diagrama equivalente en Mermaid (se renderiza en GitHub / VS Code):

```mermaid
flowchart TD
    UI["index.html + app.js<br/>formulario único"] -->|JSON| WEB["app/web.py<br/>rutas · validación · roles"]
    WEB --> BOOK["services/booking.py<br/>orquestación"]
    BOOK --> INS["services/insurance.py<br/>aseguradora simulada"]
    BOOK --> HOSP["services/hospital.py<br/>catálogo + franjas"]
    BOOK --> AUD["app/audit.py<br/>registro append-only"]
    BOOK --> DB["app/db.py<br/>SQLite + invariantes"]
    INS --> DB
    HOSP --> DB
    DB --> SQLITE[("data/rds.sqlite")]
    SEC["app/security.py<br/>HMAC + tokens"] -.-> INS
    CFG["app/config.py<br/>rutas · host · puerto"] -.-> DB
```

---

## 3. Módulos y responsabilidades

| Archivo | Responsabilidad | Estado | Punto de sustitución |
|---|---|---|---|
| `seed.py` | Genera hospitales, franjas, pólizas y pacientes ficticios de forma determinista | ✅ D+2 | Añadir `--providers 3` si hiciera falta más volumen |
| `app/config.py` | Rutas derivadas de `__file__`, host/puerto, clave HMAC | ✅ D+2 | Variables `RDS_*` |
| `app/schema.sql` | Modelo mínimo con restricciones como garantía | ✅ D+2 | `PRAGMA user_version` para migraciones |
| `app/db.py` | Conexión, transacciones, `verify_invariants()`, `pii_report()` | ✅ D+2 | — |
| `app/security.py` | Normalización, HMAC-SHA256, tokens opacos, comparación en tiempo constante | ✅ D+2 | Rotación de clave (ver §7) |
| `app/audit.py` | Escritura del registro de auditoría | ✅ D+2 | Exportar a fichero |
| `app/services/insurance.py` | Verificación de póliza contra la aseguradora **simulada** | ✅ | Interfaz `InsuranceProvider` → implementación real |
| `app/services/hospital.py` | Búsqueda de franjas por especialidad / ciudad / ventana temporal | ✅ (sustituido por `scheduling/`) | Interfaz `HospitalDirectory` |
| `app/services/booking.py` | Transacción: reclamar franja → crear cita → auditar | ✅ | — |
| `app/retention.py` | Aplica los plazos de conservación de `PRIVACY.md` §3; libera franjas vía el contrato de D3 | ✅ | Cambiar los plazos en las cuatro constantes |
| `app/web.py` + `app/__main__.py` | HTTP, validación, roles; `python -m app` | ✅ | Cambiar a un framework sin tocar los servicios |
| `app/static/*` | Interfaz en castellano, inglés y chino; accesibilidad WCAG 2.1 AA, añadir la cita al calendario e imprimirla (D4, `ACCESIBILIDAD.md`) | ✅ | — |
| `tests/*` | 207 pruebas: modelo, flujo, i18n, contratos, integración, reglas de D2 (`tests/insurance/`), accesibilidad (`tests/accessibility/`), instalabilidad y robustez (`tests/test_robustness.py`) | ✅ | Crecer con los caminos de fallo de D2/D3 |

---

## 4. Flujo principal y códigos de fallo

```
1. Admisión        POST /api/appointments  (formulario único)
   ├─ valida alias/birth_year/city/número de seguro (formato)
   └─ ALIAS_EN_USO            → 409  el alias ya existe (se avisa aquí, antes de elegir hueco)
2. Verificación    insurance.verify(hash(número))
   ├─ PÓLIZA_DESCONOCIDA      → 400  "No encontramos esa póliza"
   ├─ PÓLIZA_NO_VIGENTE       → 409  EXPIRED / SUSPENDED
   ├─ AUTORIZACION_REQUERIDA  → 409  requires_authorization = 1
   └─ ESPECIALIDAD_NO_CUBIERTA→ 409  coverage sin la especialidad pedida
3. Emparejamiento  hospital.search(especialidad, ciudad, ventana)
   ├─ HOSPITAL_NO_ACEPTA_ASEGURADORA → 409  accepted_providers
   └─ SIN_FRANJAS             → 404  "No hay huecos en la ventana pedida"
   Revisión (sólo interfaz): elegir un hueco no reserva nada; el paciente
   revisa el resumen y sólo «Confirmar cita» llama a la reserva
4. Reserva         booking.create(...)  dentro de BEGIN IMMEDIATE
   ├─ FRANJA_OCUPADA          → 409  UPDATE ... WHERE taken = 0 devuelve 0 filas
   └─ OK → código de confirmación RDS-XXXXXX
5. Confirmación    GET /api/appointments/<código>   (requiere token de acceso)
   └─ datos de la cita + qué llevar + cancelar / reprogramar
```

Los cinco caminos de fallo son **tipos de error del dominio**, no cadenas de
texto sueltas: el frontend los traduce a mensajes en castellano y el backend
los registra en `audit_log` (`INSURANCE_REJECTED`, `SLOTS_SEARCHED`, ...).

---

## 5. Por qué esto se sostiene frente a preguntas de seguridad

| Pregunta | Respuesta anclada en el código |
|---|---|
| "¿Dónde está el nombre del paciente?" | No existe columna: `PRAGMA table_info(patient)` lo demuestra (`tests/test_data_model.py::test_patient_table_has_no_personal_identifier_columns`). |
| "¿Y si vuelcan la base de datos?" | Los números de póliza sólo existen como HMAC-SHA256 con clave en `data/.secret`, fuera de la base. Fuerza bruta offline inviable sin la clave. `seed.py` **falla** si detecta un número en claro en el fichero. |
| "¿Por qué no SHA-256 a secas?" | Porque el espacio de números de póliza es pequeño; un digest sin clave se revierte por diccionario. Por eso HMAC. |
| "¿Cómo se impide el doble booking?" | Dos capas: índice único parcial `ux_appointment_active_slot` y `UPDATE slot SET taken=1 WHERE id=? AND taken=0` con `rowcount` dentro de `BEGIN IMMEDIATE`. La comprobación no depende de un `if` en Python. |
| "¿Y el acceso?" | `access_token` opaco (32 bytes) que sólo se guarda como SHA-256; el paciente ve exclusivamente sus citas. Comparación con `hmac.compare_digest`. |
| "¿Servicio expuesto a la red?" | No: `RDS_HOST` por defecto `127.0.0.1`. |
| "¿Borrar datos deja rastro personal?" | `appointment` cae por `ON DELETE CASCADE`, `policy.patient_id` pasa a `NULL` y `audit_log` **no** tiene FK: conserva `subject_ref = "patient:7"`, que no es dato personal. |

---

## 6. Modelo de datos

```
hospital 1 ──< slot 1 ──< appointment >── 1 patient >── 0..1 policy
                                                        (patient_id NULL-able)

audit_log  (sin FK: sobrevive al borrado; subject_ref pseudónimo)
```

Invariante central verificada por `db.verify_invariants()`:

> `slot.taken = 1` **si y sólo si** existe una cita `CONFIRMED` sobre esa franja.

`seed.py` y la suite de pruebas la comprueban en cada ejecución, de modo que
una futura cancelación mal implementada rompe los tests en vez de corromper
datos en silencio.

---

## 7. Portabilidad y reproducibilidad

* **Cero dependencias**: sólo biblioteca estándar de Python ≥ 3.10 (`sqlite3`,
  `http.server`, `hashlib`, `hmac`, `unittest`). `requirements.txt` lo declara
  explícitamente.
* **Rutas**: todas derivan de `Path(__file__).resolve()`. `python -m app`
  funciona desde cualquier directorio de trabajo.
* **Reconstruible**: `python seed.py --reset` borra y regenera la base con
  semilla fija (`RNG_SEED = 42`); mismo día de referencia ⇒ mismo dataset
  (`tests/test_data_model.py::test_seed_is_deterministic`).
* **Configurable sin editar código**: `RDS_HOST`, `RDS_PORT`, `RDS_DB`,
  `RDS_DATA_DIR`, `RDS_SECRET`.
* **Transportable**: copiar el directorio del proyecto (sin `data/`) a otra
  máquina con Python 3.10+ basta; `seed.py --reset` recrea todo.

---

## 8. Limitaciones conocidas

Se documentan en detalle en `HANDOVER.md`. Las que ya condicionan el diseño:

1. **La clave HMAC viaja con la instancia**: perder `data/.secret` inutiliza
   los digests almacenados (no los descifra: los vuelve no verificables).
2. **Un único proceso**: `http.server` con hilos; adecuado para demo, no para
   concurrencia real.
3. **Zona horaria**: fechas naive en hora local, sin aritmética de cambio de
   hora. Para una demo de 3 minutos es irrelevante; se declara.
4. **Sin autenticación real de paciente**: el token de acceso es el único
   factor, emitido una vez; no hay recuperación de credenciales.
