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
| **Ficheros** | `app/web.py`, `app/i18n/**`, `app/services/booking.py`, `app/retention.py`, `seed.py` (la interfaz es de D4) | `app/services/insurance/**` | `app/services/scheduling/**` |
| **Tablas** | `patient`, `appointment`, `audit_log` | `policy`, `d2_*` | `hospital`, `slot` |
| **Contrato que debe cumplir** | los dos, como consumidor | `contracts/insurance_v1.py` | `contracts/scheduling_v1.py` |
| **Pruebas** | flujo completo + fallos + privacidad | 11 casos (contrato v1.0) | 21 casos (contrato v1.1) |

D4 (accesibilidad y móvil) no aparece en la tabla porque **no tiene contrato**:
no es un servicio que otros dominios consuman, es la interfaz que consume a los
tres. Lo vigilan 34 pruebas estáticas en `tests/accessibility/` y 10 de
instalabilidad en `tests/test_installability.py`. Su desglose está en §2b.

### 2b. D4 · accesibilidad y móvil (añadido el 2026-12-09)

D4 no estaba en el reparto original: salió del trabajo de accesibilidad que
David empezó por su cuenta y que el grupo decidió reconocer como dominio propio.
Su dueño es David; su zona es `app/static/**`, `ACCESIBILIDAD.md` y
`tests/accessibility/**`.

La parte «móvil» es la que más fácilmente se presta a discusión, así que queda
desglosada. La regla que se aplicó: **quien implementa y quien firma son dos
columnas distintas, y las dos se escriben.**

| Pieza de la parte móvil | Implementa | Firma |
|---|---|---|
| Objetivos táctiles de 44 px, tamaños en `rem`, verificación de zoom, gestión del foco, panel de accesibilidad, glosario en lenguaje claro | D4 | D4 |
| `manifest.webmanifest`, iconos 192/512 y *maskable*, `theme-color`, `apple-touch-icon`, `viewport-fit=cover`, áreas seguras, worker sin caché, tipos MIME en `web.py` | D1 | D4 (aceptado con un cambio: quitar el bloqueo de orientación, WCAG 1.3.4) |
| Contenido y estructura de la página, `app.js` | D4 | D4 |
| Añadir la cita al calendario (`.ics`) e imprimirla; cambiar de idioma redibuja huecos y cita sin perder el foco (2026-12-13) | D4 | D4 |
| Tres textos nuevos por idioma en `app/i18n` para esos botones (2026-12-13) | D4 | D1 (pendiente de su visto bueno) |

Contexto de la decisión: D4 consideró que, por tiempo, «basta con la vista web
que se puede poner desde el navegador» y dejó la PWA completa como trabajo
futuro (`HANDOVER.md` §5.1). D1 implementó el mínimo que hace verdadera esa
frase —sin manifest, «añadir a pantalla de inicio» deja un icono que es una
captura de pantalla y mantiene la barra de direcciones— y D4 lo revisó.

La lección, si alguien repite este reparto: **las fronteras difusas se resuelven
con registro, no con memoria.** Por eso `OWNERSHIP.md` tiene una fila para esa
aportación, con su estado de revisión y la excepción declarada (se hizo
directamente en `main`, saltándose la regla de rama del mismo día).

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

> Este calendario son los **hitos**. La agenda operativa —día a día, con la
> comprobación de cada tarea y el orden que se decidió— está en `AGENDA.md`.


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

Existe una implementación de **referencia** escrita por D1 para arrancar el flujo
antes de que los dominios tuvieran dueño. **Los dos ya están entregados**: D2 el
2026-11-29 y D3 el 2026-12-14; las referencias siguen en el historial de git pero
no son la implementación entregada. Sólo queda esta sección como procedimiento
si en el futuro un dominio vuelve a quedarse sin dueño.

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
