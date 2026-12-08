# ACCESIBILIDAD · Interfaz de paciente del prototipo RDS

> Objetivo: **WCAG 2.1 nivel AA** en la interfaz de una página (`app/static/`).
> Prototipo docente: comprobado con pruebas automáticas y en navegador, sin
> auditoría con personas usuarias (ver §4).

---

## 1. Criterios y dónde se cumplen

| Criterio WCAG | Qué significa aquí | Dónde |
|---|---|---|
| 1.3.1 Información y relaciones | Cada campo está dentro de su `<label>`; el paso actual de la barra se expone con `aria-current="step"`, no sólo con color | `index.html`, `setPhase()` |
| 1.4.3 Contraste mínimo | Todo el texto supera 4,5:1 en tema claro y oscuro (medido: de 5,6:1 a 8,6:1) | `style.css` |
| 2.1.1 Teclado | Sólo controles nativos (`input`, `select`, `button`): todo se usa con Tab, Mayús+Tab, Intro y espacio | `index.html`, `app.js` |
| 2.2.2 Pausar, detener, ocultar | El indicador de carga sólo aparece mientras se carga: `[hidden]` siempre gana a la regla `display` | `style.css` |
| 2.3.3 Animación por interacciones | Con "reducir movimiento" activado en el sistema, el spinner no gira | `style.css` |
| 2.4.1 Evitar bloques | Enlace para saltar al formulario, visible al recibir el foco | `index.html` |
| 2.4.3 Orden del foco | Al cambiar de pantalla (huecos, revisión, cita confirmada, vuelta al formulario) el foco va al título de la nueva sección; al cargar la página no se mueve | `show()` |
| 2.4.7 Foco visible | Contorno de 2 px en campos y botones | `style.css` |
| 3.1.1 / 3.1.2 Idioma | `<html lang>` cambia con es / en / zh y cada botón de idioma lleva su `lang`, así el lector pronuncia bien | `applyI18n()`, `renderLangs()` |
| 3.3.1 Identificación de errores | El mensaje se anuncia (`role="alert"`); el campo culpable queda con `aria-invalid` (y borde rojo visible), enlazado al mensaje con `aria-describedby` y con el foco | `showError()` |
| 3.3.4 Prevención de errores | Elegir un hueco no reserva nada: una pantalla de revisión muestra fecha, centro, especialidad, alias y póliza (····1001) y sólo «Confirmar cita» guarda los datos; además la cita se puede cancelar | `selectSlot()`, `book()` |
| 3.3.3 Sugerencias ante errores | Cada campo tiene su propio mensaje que dice cómo corregirlo ("Revisa el año de nacimiento: 4 cifras, entre 1900 y el año actual") en lugar de "Revisa los campos marcados" | `showError()`, claves `error.field.*` |
| 3.3.2 Etiquetas o instrucciones | Ayudas visibles bajo el alias y el número de póliza | `index.html` |
| 4.1.2 Nombre, función, valor | Botones nativos, `aria-pressed` en el idioma activo, nombre traducido de la barra de pasos | `index.html`, `applyI18n()` |
| 4.1.3 Mensajes de estado | "Verificando…" en una región `aria-live="polite"`; errores con `role="alert"`; éxitos (cita cancelada, datos borrados) en una región propia con `role="status"`, en verde y no con el estilo de error | `index.html`, `showStatus()` |

---

## 2. Cambios del 2026-12-08

1. **Spinner siempre visible (fallo).** `.busy { display: flex }` anulaba el
   atributo `hidden`, así que el indicador giraba sin parar aunque no se
   cargara nada. Regla global `[hidden] { display: none !important; }`.
2. **Foco al cambiar de pantalla.** Los títulos de sección tienen
   `tabindex="-1"` y `show()` les da el foco, salvo durante el arranque.
3. **Barra de pasos.** `aria-current="step"` en el paso activo y nombre
   accesible traducido (clave `steps.label` en los tres catálogos) en lugar de
   "progreso" fijo en castellano.
4. **Errores por campo.** Si el error trae `field` (o es `INVALID_POLICY_FORMAT`
   o `ALIAS_TAKEN`), el campo se marca, se enlaza al mensaje y recibe el foco.
   Las marcas se limpian al volver a enviar. La validación local señala el
   primer campo vacío.
5. **Movimiento reducido.** `@media (prefers-reduced-motion: reduce)` detiene
   el spinner.
6. **Mensaje de error incompleto (fallo).** La función que rellena los mensajes
   sólo reconocía marcadores con letras, así que "la póliza terminada en
   {last4}" llegaba al paciente con el marcador sin sustituir. Ahora admite
   dígitos, y una prueba comprueba todos los marcadores de los tres catálogos.
7. **Paso de confirmación.** Antes, pulsar un hueco reservaba al instante y la
   barra saltaba del paso 3 al 5 ("Confirmar" nunca se mostraba). Ahora el
   hueco elegido se revisa en una pantalla propia (paso 4) con «Confirmar
   cita» y «Elegir otro hueco»; el botón se desactiva mientras se reserva para
   que un doble clic no reserve dos veces. El paso 2 ("Seguro") se marca
   mientras se verifica la póliza y, si se rechaza, la barra vuelve al paso 1.
8. **Póliza desconocida.** Además del mensaje, el foco va al campo de la
   póliza: lo más probable es una errata.
9. **Cancelar sin respuesta visible (fallo).** La cita se cancelaba en el
   servidor, pero la pantalla seguía diciendo "Cita confirmada" y sólo el
   botón se volvía gris. Ahora el título pasa a "Cita cancelada" y un aviso
   (`role="status"`) confirma que el hueco vuelve a estar libre. El aviso de
   "Borrar mis datos" usa la misma región en lugar del recuadro rojo de error.
10. **Alias ya en uso.** El servidor sólo lo comprueba al confirmar la cita, así
    que el aviso aparecía en la pantalla de revisión, sin el campo a mano.
    Ahora se vuelve al formulario con el foco en el alias y el campo marcado.
    Desde el mismo día el servidor ya lo comprueba al pulsar "Solicitar cita"
    (`booking.match`), así que el aviso llega antes de elegir hueco; la vuelta
    al formulario se mantiene para el caso de que otra persona coja el alias
    entre medias.
11. **Mensajes por campo y campo marcado a la vista.** El mensaje genérico
    "Revisa los campos marcados" pasa a ser uno por campo (alias, año,
    ciudad, especialidad, póliza, ventana) en los tres idiomas, y el campo con
    error tiene borde rojo: antes la marca sólo existía para el lector de
    pantalla, así que "campos marcados" no señalaba nada a la vista.
12. **Revisión de todos los campos (2026-12-08).** Se probaron 39 casos límite
    contra el servidor (alias de 2 y 33 caracteres, con correo, teléfono, DNI o
    dirección; año de 3 cifras, decimal, texto, 1899, 2027; ciudad y
    especialidad inventadas; póliza en minúsculas, sin guion, con 3 o 13
    dígitos; ventana no permitida): todos se rechazan o aceptan como debe y
    siempre con el campo culpable. En la interfaz: ciudad y especialidad
    empiezan en "Elige una opción" (antes venían preseleccionadas Barcelona y
    la primera especialidad), la marca roja se quita al corregir el campo,
    "no cubre la especialidad", "no hay huecos" y "póliza no en vigor" llevan
    al campo que hay que cambiar, y la póliza admite como máximo 19
    caracteres con mayúsculas automáticas en el móvil.

---

## 3. Cómo se ha comprobado

**Pruebas automáticas (CI):** `tests/accessibility/test_static_a11y.py`, 23
pruebas con la biblioteca estándar que leen el HTML, el CSS, el JavaScript y
los catálogos: idioma declarado, enlace de salto, etiqueta en cada campo,
regiones de aviso, títulos enfocables, nombre traducido de la barra de pasos,
regla `[hidden]`, regla de movimiento reducido, contraste de todos los pares de
color en los dos temas y presencia de los ganchos de foco y error en `app.js` y que todos los
marcadores de los mensajes (`{last4}`…) se sustituyen, que la barra recorre
los cinco pasos, que elegir un hueco no lo reserva y que cancelar o borrar
los datos se anuncian como éxito y no como error.

```bash
python -m unittest tests.accessibility.test_static_a11y -v
```

**Navegador:** recorrido automatizado con Chrome (Playwright) sobre la app en
marcha: 24 comprobaciones superadas (spinner oculto en reposo, foco al cambiar
de pantalla, paso actual, errores por campo de cliente y de servidor, nombre de
la barra en los tres idiomas, movimiento reducido y ningún error de
JavaScript). El script no está en el repositorio porque el proyecto no admite
dependencias externas.

**Recomendado antes de la demo (manual, 5 minutos):** recorrer el flujo sólo
con el teclado y, en macOS, con VoiceOver (Cmd+F5).

---

## 4. Límites conocidos

* No se ha probado con personas usuarias ni con lectores de pantalla de
  Windows (NVDA, JAWS).
* El zoom al 200 % y el ajuste a 320 px de ancho (1.4.4, 1.4.10) no se han
  verificado formalmente; el diseño usa una rejilla adaptable y `viewport`.
* No hay tema de alto contraste propio; se respeta el modo oscuro del sistema.
* El código de confirmación (`RDS-XXXXXX`) lo lee cada lector a su manera
  (letra a letra o en bloque).
