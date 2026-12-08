# EQUIPO · Reparto en tres dominios y ensamblaje

> Propuesta cerrada el **2026-11-25**. El objetivo es que tres personas puedan
> trabajar **en paralelo sin pisarse**, y que el proyecto se pueda ensamblar y
> demostrar aunque un dominio vaya con retraso.

---

## 1. Por qué por dominios y no por capas

Repartir "uno el frontend, otro el backend, otro la base de datos" obliga a los
tres a tocar los mismos ficheros y a esperarse mutuamente. Repartir por
**dominio de negocio** sólo crea una dependencia: la interfaz. Y la interfaz se
puede congelar el primer día.

```
        ┌──────────────────────────────────────────────┐
        │ D1 · Orquestación + interfaz de paciente      │
        │      formulario único, i18n es/en/zh,         │
        │      citas, cancelación, privacidad           │
        └───────────────┬──────────────┬───────────────┘
                        │              │
        contracts/insurance_v1.py      contracts/scheduling_v1.py
                        │              │
        ┌───────────────▼──────┐  ┌────▼─────────────────────┐
        │ D2 · Seguros          │  │ D3 · Hospitales y franjas │
        │   elegibilidad        │  │   búsqueda, hold, reserva │
        │   tabla policy        │  │   tablas hospital y slot  │
        └───────────────────────┘  └───────────────────────────┘
```

---

## 2. Qué entrega cada dominio

| | D1 | D2 | D3 |
|---|---|---|---|
| **Interfaz que expone** | HTTP + HTML | `InsuranceProvider` | `HospitalDirectory` |
| **Ficheros** | `app/web.py`, `app/static/**`, `app/i18n/**`, `app/services/booking.py` | `app/services/insurance/**` | `app/services/scheduling/**` |
| **Tablas** | `patient`, `appointment`, `audit_log` | `policy` | `hospital`, `slot` |
| **Contrato que debe cumplir** | los dos, como consumidor | `contracts/insurance_v1.py` | `contracts/scheduling_v1.py` |
| **Pruebas** | flujo completo + fallos + privacidad | 11 casos (contrato v1.0) | 21 casos (contrato v1.1) |

---

## 3. Cómo se ensambla

```bash
python seed.py --reset              # datos ficticios deterministas
python -m contracts.check           # ¿encajan los tres dominios?
python -m app                       # http://127.0.0.1:8000
```

`contracts.check` es la puerta. Devuelve:

| Código | Significado | Qué hacer |
|---|---|---|
| `0` | verde: los tres dominios encajan | ensamblar y demostrar |
| `1` | rojo: un dominio no cumple el contrato | el fallo señala el caso exacto; es de ese dominio |
| `2` | incompleto: algún dominio no está implementado | `NOT READY`, no es un fallo de nadie todavía |

Cambiar de implementación **no requiere tocar código**:

```bash
RDS_IMPL_INSURANCE=app.services.insurance.demo:build
RDS_IMPL_SCHEDULING=app.services.scheduling.demo:build
```

Eso es lo que permite que un dominio se reescriba entero sin tocar D1.

---

## 4. Calendario y puntos de control

| Fecha | Hito | Quién |
|---|---|---|
| 2026-11-25 | Modelo de datos, seed, contratos v1.0, i18n | D1 ✔ |
| **2026-11-27 (D+2)** | **cada dominio con su contrato en verde o un mensaje de estado** | todos |
| 2026-11-30 (D+5) | flujo completo demostrable (los tres dominios ensamblados) | D1 + los otros dos |
| 2026-12-04 (D+9) | caminos de fallo, privacidad, pruebas completas | todos |
| 2026-12-13 | congelación de funcionalidad: a partir de aquí sólo se corrige (propuesta, actualizada el 2026-12-08) | todos |
| **2026-12-16** | entrega y defensa (antes 2026-12-08; fecha actualizada en el grupo) | todos |

**Regla del punto de control**: no hace falta tener el dominio terminado el
día 27. Hace falta **decir en qué punto está**. Un mensaje de dos líneas vale
más que el silencio, porque el silencio obliga a los demás a suponer.

---

## 5. Definición de "hecho" (por dominio)

1. `python -m contracts.check` verde para ese dominio, sin *skips*.
2. El dueño puede explicar cada regla que ha escrito (se pregunta en la defensa).
3. `HANDOVER-D2.md` / `HANDOVER-D3.md` actualizados con límites conocidos.
4. `OWNERSHIP.md` con la fecha de entrega.

---

## 6. Si un dominio no llega a tiempo

Existe una implementación de **referencia** de D2 y D3, escrita por D1, que
cubre el camino feliz y los códigos de error para que la demostración de D+5
no se caiga. Se puede usar, reescribir o borrar.

Tres reglas para que esto no se convierta en un problema:

1. La referencia **no cuenta como entrega** del dominio: no tiene la
   profundidad de negocio y lo dice en su cabecera.
2. Si se usa, se anota en `OWNERSHIP.md` como sustitución, **con fecha y autor**.
3. Si nadie se hace cargo del dominio, se dice en el grupo y se decide entre
   todos (y con el profesor si hace falta). Ocultarlo no es una opción: la
   defensa se hace por dominio y cada uno firma el suyo.

---

## 7. Reglas de convivencia del repositorio

* `contracts/**` y `tests/contracts/**` están **congelados**: cambiarlos exige
  avisar en el grupo y bumpear la versión.
* Cada dominio trabaja en su carpeta: conflictos de merge casi imposibles.
* Nada de `pip install`: todo con biblioteca estándar (`requirements.txt`).
* Sin datos personales reales: todo ficticio. Ver `PRIVACY.md`.
* Un commit pequeño por día, con mensaje claro. El historial es la prueba de
  quién hizo qué, y protege a todos.
