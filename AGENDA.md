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
| **12-10** | jue | **Escalón 1 de D3**: ¿existe `feat/d3-alexis` con algún commit? | Alexis (lo comprueba D1) | `git ls-remote --heads origin` |
| 12-10 | jue | Si no existe: un mensaje, sin reproche, con la fecha límite del 13 | D1 | enviado y anotado |
| **12-11** | vie | Ensayo 1: escritorio, los tres idiomas, cronometrado | Longyun Ren | ≤ 3 min, sin saltos de idioma raros |
| 12-11 | vie | Ensayo en móvil: instalación real y pantalla completa | Longyun Ren | icono en el cajón de apps, sin barra de direcciones |
| **12-12** | sáb | **Escalón 2 de D3**: `search()` en verde | Alexis | casos de contrato de `search` |
| 12-12 | sáb | Ensayo 2: incluye las tres rutas de fallo | Longyun Ren | póliza no vigente, sin huecos, hospital que rechaza |
| **12-13** | dom | **Congelación de funcionalidad**: a partir de aquí sólo se corrige | todos | se avisa en el grupo al terminar |
| 12-13 | dom | Revisión de congelación | D1 | las tres órdenes de §3, todas en verde |
| 12-13 | dom | Cierre de D3: cada método que no esté en verde se anota con la referencia | D1 | fila en `OWNERSHIP.md`, sin cambiar de dueño |
| 12-14 | lun | Documentación definitiva: coherencia entre README, PRIVACY, ARCHITECTURE, HANDOVER y ACCESIBILIDAD | D1 | ningún `TODO` ni fecha antigua (queda el 8 de diciembre en algún sitio) |
| **12-15** | mar | Paquete final y **aceptación por tu parte** | D1 construye, Longyun Ren acepta | `python tools/package.py --verify` |
| **12-16** | mié | **Entrega** | Longyun Ren | zip + enlace del repositorio |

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

## 5. Plan de cierre (decidido el 2026-12-12)

**Estado de la congelación (12-13, 20:30)**

* `python -m contracts.check` → 32/32, verde
* `python -m unittest discover -s tests -t .` → 187 pruebas, OK
* `python tools/package.py --verify` → el zip se extrae, siembra, se autocomprueba y pasa la suite
* David entregó sus guiones (`contrib/D2-david.md`, `contrib/D4-david.md`) y dos funciones
  (exportar la cita a `.ics` e imprimirla) más un arreglo de cambio de idioma; 187 pruebas
* D3: **entregado el 12-14** en la rama `d3-alexis`; revisado y fusionado en `main`
  (`9408ef9`): gate 32/32, 207 pruebas, `seed` y `--selftest` en verde. El plan de
  cobertura del 12-15 y la rama local `prep/d3-cierre` se retiran sin usarse
* 12-15: datos de demo de D3 (`d3-demo-data`) fusionados; suite **215 pruebas**, gate 32/32


El escalón de D3 del §2 queda sustituido por esto. La lógica: **no se reasigna
un dominio por la espalda, pero la entrega no depende de una respuesta.**

```
12-13 (dom) 08:00  Último aviso a D3, por escrito: rama o guion antes de las 20:30
12-13 (dom) 20:30  ¿Ha cambiado algo?
                    ├─ sí  → se revisa y se integra como cualquier otra aportación
                    └─ no  → CONGELAMOS con lo que hay (todo en verde)
                             y cada uno escribe su guion en `contrib/`
                             (D1 lo escribe, a David se le pide el suyo)
12-15 (mar) 21:00  ¿Han llegado guiones / implementación?
                    ├─ sí  → se regenera la presentación final con la plantilla oficial
                    └─ no  → turno de noche: D3 a cargo de D1 + prueba de
                             congelación; a Alexis se le pide revisar D3 y
                             escribir su guion para el mazo
12-16 (mié)        Entrega: zip (`tools/package.py --verify`) + presentación
                   (`tools/make_template_deck.py`, 11 diapositivas de la plantilla oficial)
```

### Reglas que no se rompen en el cierre

1. **Nadie escribe el guion de otro.** Si falta, el mazo muestra `PENDIENTE`:
   es más honesto un hueco visible que un párrafo atribuido a quien no lo hizo.
2. **La congelación no se mueve por una esperanza.** El 13 se congela con lo que
   esté verde; lo que llegue después entra sólo si no rompe nada.
3. **A quien no entregó se le da un papel, no una acusación**: revisar D3 y
   firmar su parte. Un revisor tiene algo que hacer; un acusado, sólo que
   defenderse.

### Estado de los guiones

| Bloque | Estado | Quién |
|---|---|---|
| D1 · orquestación, privacidad, integración | escrito (`contrib/D1-longyun.md`) | Longyun Ren |
| D2 · seguros | escrito (`contrib/D2-david.md`) | David |
| D4 · accesibilidad y móvil | escrito (`contrib/D4-david.md`) | David |
| D3 · hospitales y franjas | escrito e implementado (`contrib/D3-alexis.md`) | Alexis |

La presentación final usa la plantilla oficial de la asignatura (11 diapositivas
en el orden del enunciado), no el mazo de contribuciones:
`python tools/make_template_deck.py`.

