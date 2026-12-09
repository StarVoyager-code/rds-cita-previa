# AGENDA · 2026-12-09 → 2026-12-16

> Entrega: **2026-12-16**. Esta agenda es **operativa**: cada fila tiene una
> comprobación concreta y se marca al terminar.
> Qué es cada dominio: `EQUIPO.md`. Quién firma qué: `OWNERSHIP.md`.
> Qué falta y por qué: `HANDOVER.md`.

---

## 1. Criterio de ordenación

Los tres trabajos que quedan no son intercambiables, y este es el motivo del
orden elegido:

| Trabajo | Cuándo | Por qué ahí |
|---|---|---|
| **Regresión entre dominios** | primero (12-09) | Es código y no depende de nadie. Si se deja para el final y aparece un fallo, ya no hay margen para arreglarlo |
| **Ensayos cronometrados** | 12-11 y 12-12 | Necesitan la interfaz estable: si se ensaya antes de cerrar textos, se ensaya dos veces. Y si el ensayo destapa un fallo de UI, todavía queda el 12-12 para arreglarlo |
| **Escalón de D3** | 12-10 / 12-12 / 12-13 | No depende de nosotros: son fechas que se comprueban, no tareas que se hacen. La comprobación es barata (un comando) y la decisión cae en la congelación |

---

## 2. Calendario

| Fecha | Día | Tarea | Quién | Comprobación |
|---|---|---|---|---|
| **12-09** | mié | Regresión entre dominios: cambiar la implementación de D2 o D3 no altera el flujo de D1 | D1 | pruebas nuevas en `tests/` + `python -m contracts.check` |
| 12-09 | mié | Alinear el guion de demo del README con el paso de confirmación que añadió D4 | D1 | recorrer el guion de arriba abajo sin saltarse pasos |
| **12-10** | jue | **Escalón 1 de D3**: ¿existe `feat/d3-kyrz95` con algún commit? | Kyrz95 (lo comprueba D1) | `git ls-remote --heads origin` |
| 12-10 | jue | Si no existe: un mensaje, sin reproche, con la fecha límite del 13 | D1 | enviado y anotado |
| **12-11** | vie | Ensayo 1: escritorio, los tres idiomas, cronometrado | Simón | ≤ 3 min, sin saltos de idioma raros |
| 12-11 | vie | Ensayo en móvil: instalación real y pantalla completa | Simón | icono en el cajón de apps, sin barra de direcciones |
| **12-12** | sáb | **Escalón 2 de D3**: `search()` en verde | Kyrz95 | casos de contrato de `search` |
| 12-12 | sáb | Ensayo 2: incluye las tres rutas de fallo | Simón | póliza no vigente, sin huecos, hospital que rechaza |
| **12-13** | dom | **Congelación de funcionalidad**: a partir de aquí sólo se corrige | todos | se avisa en el grupo al terminar |
| 12-13 | dom | Revisión de congelación | D1 | las tres órdenes de §3, todas en verde |
| 12-13 | dom | Cierre de D3: cada método que no esté en verde se anota con la referencia | D1 | fila en `OWNERSHIP.md`, sin cambiar de dueño |
| 12-14 | lun | Documentación definitiva: coherencia entre README, PRIVACY, ARCHITECTURE, HANDOVER y ACCESIBILIDAD | D1 | ningún `TODO` ni fecha antigua (queda el 8 de diciembre en algún sitio) |
| **12-15** | mar | Paquete final y **aceptación por tu parte** | D1 construye, Simón acepta | `python tools/package.py --verify` |
| **12-16** | mié | **Entrega** | Simón | zip + enlace del repositorio |

> Tu disponibilidad: clases de 16:00 a 20:00 de lunes a viernes. Por eso los
> ensayos y la aceptación están puestos en horario de tarde-noche o en fin de
> semana; D1 puede trabajar en cualquier franja.

---

## 3. Las tres órdenes, al terminar cualquier cambio

```bash
python -m contracts.check                    # ¿siguen encajando los dominios?
python -m unittest discover -s tests -t .    # la suite completa
python tools/package.py --verify             # el zip se extrae y se ejecuta
```

Si la tercera falla, el paquete no existe, por muy verde que esté el repositorio:
un archivo que no arranca solo no cuenta como entregado.

---

## 4. Riesgos y reacción prevista

| Riesgo | Probabilidad | Reacción |
|---|---|---|
| D3 sigue sin rama el 12-13 | media | no se retira el dominio: se anota qué método queda con la referencia y se dice en `HANDOVER.md` §2 |
| El ensayo destapa un fallo de interfaz | media | el 12-12 sigue siendo día de arreglo; el 13 congela |
| El paquete falla en la verificación | baja | el 12-14 es colchón y el 12-15 hay día completo |
| Alguien toca `contracts/` | baja | el gate se pone rojo y el commit no se puede defender; revertir y avisar |
| Se descubre que una demo no se puede reproducir | baja | `seed --reset` + guion del README son la fuente de verdad, no la memoria |
