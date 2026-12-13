# ACCESIBILIDAD · Interfaz de paciente del prototipo RDS

> Objetivo: **WCAG 2.1 nivel AA** en la interfaz de una página (`app/static/`).
> Prototipo docente: comprobado con pruebas automáticas y en navegador, sin
> auditoría con personas usuarias (ver §4).
>
> Responsable: David, como **D4 · accesibilidad y móvil** desde el 2026-12-09
> (`app/static/**`, este documento y `tests/accessibility/`; ver `OWNERSHIP.md`).

---

## 1. Criterios y dónde se cumplen

| Criterio WCAG | Qué significa aquí | Dónde |
|---|---|---|
| 1.3.1 Información y relaciones | Cada campo está dentro de su `<label>`; el paso actual de la barra se expone con `aria-current="step"`, no sólo con color | `index.html`, `setPhase()` |
| 1.3.4 Orientación | Instalada en el móvil, la app sigue la orientación del dispositivo (vertical u horizontal): el manifest no la fija | `manifest.webmanifest` |
| 1.4.3 Contraste mínimo | Todo el texto supera 4,5:1 en tema claro y oscuro (medido: de 5,6:1 a 8,6:1) | `style.css` |
| 1.4.4 Cambio de tamaño del texto | Con el navegador al 200 % (equivale a 640 px de ancho) no se pierde ni se corta nada; además, el botón Accesibilidad sube el texto al 125 % o al 150 % y todos los tamaños están en `rem`, así que también siguen el tamaño de letra configurado en el navegador | `style.css`; medido (§4) |
| 1.4.6 Contraste mejorado (AAA) | Con «Contraste alto» del botón Accesibilidad, todo el texto supera 7:1, en claro y en oscuro | `style.css` (`data-contrast`) |
| 1.4.10 Ajuste del contenido | A 320 px (móvil pequeño o zoom al 400 %) no hay desplazamiento horizontal ni elementos fuera de la pantalla: el formulario pasa a una columna y los botones se apilan | `style.css`; medido (§4) |
| 2.1.1 Teclado | Sólo controles nativos (`input`, `select`, `button`): todo se usa con Tab, Mayús+Tab, Intro y espacio | `index.html`, `app.js` |
| 2.2.2 Pausar, detener, ocultar | El indicador de carga sólo aparece mientras se carga: `[hidden]` siempre gana a la regla `display` | `style.css` |
| 2.3.3 Animación por interacciones | Con "reducir movimiento" activado en el sistema, o con «Reducir animaciones» en el botón Accesibilidad, el spinner no gira | `style.css` |
| 2.4.1 Evitar bloques | Enlace para saltar al formulario, visible al recibir el foco | `index.html` |
| 2.4.3 Orden del foco | Al cambiar de pantalla (huecos, revisión, cita confirmada, vuelta al formulario) el foco va al título de la nueva sección; al cargar la página no se mueve | `show()` |
| 2.5.8 Tamaño del objetivo (AA, WCAG 2.2) y 2.5.5 (AAA) | Todo lo que se pulsa mide al menos 44×44 px: botones de idioma, campos, desplegables, huecos, botones y el enlace de salto | `style.css`; medido (§4) |
| 2.4.7 Foco visible | Contorno de 2 px en campos y botones | `style.css` |
| 3.1.1 / 3.1.2 Idioma | `<html lang>` cambia con es / en / zh y cada botón de idioma lleva su `lang`, así el lector pronuncia bien | `applyI18n()`, `renderLangs()` |
| 3.3.1 Identificación de errores | El mensaje se anuncia (`role="alert"`); el campo culpable queda con `aria-invalid` (y borde rojo visible), enlazado al mensaje con `aria-describedby` y con el foco | `showError()` |
| 3.1.3 Palabras poco frecuentes (AAA) | Desplegable «¿Dudas con alguna palabra?» con *alias*, *póliza*, *ventana temporal*, *carencia*, *autorización previa* y *código de confirmación* explicados en una frase, en los tres idiomas | `index.html` (`#help`) |
| 3.2.6 Ayuda consistente (A, WCAG 2.2) | Ese desplegable está fuera de las pantallas, siempre en el mismo sitio (al final), disponible en el formulario, los huecos, la revisión y la cita | `index.html` (`#help`) |
| 3.3.4 Prevención de errores | Elegir un hueco no reserva nada: una pantalla de revisión muestra fecha, centro, especialidad, alias y póliza (····1001) y sólo «Confirmar cita» guarda los datos; además la cita se puede cancelar | `selectSlot()`, `book()` |
| 3.3.3 Sugerencias ante errores | Cada campo tiene su propio mensaje que dice cómo corregirlo ("Revisa el año de nacimiento: 4 cifras, entre 1900 y el año actual") en lugar de "Revisa los campos marcados" | `showError()`, claves `error.field.*` |
| 3.3.2 Etiquetas o instrucciones | Ayudas visibles bajo el alias y el número de póliza | `index.html` |
| 4.1.2 Nombre, función, valor | Botones nativos, `aria-pressed` en el idioma activo, nombre traducido de la barra de pasos | `index.html`, `applyI18n()` |
| 4.1.3 Mensajes de estado | "Verificando…" en una región `aria-live="polite"`; errores con `role="alert"`; éxitos (cita cancelada, datos borrados, cita descargada para el calendario) en una región propia con `role="status"`, en verde y no con el estilo de error | `index.html`, `showStatus()` |

---

## 2. Botón «Accesibilidad» (preferencias de visualización)

En la cabecera, junto a los idiomas, un botón abre un panel con:

| Opción | Valores | Para quién |
|---|---|---|
| Tamaño del texto | Normal · Grande (125 %) · Muy grande (150 %) | Personas mayores o con baja visión |
| Tema | Como el sistema · Claro · Oscuro | Sensibilidad a la luz |
| Contraste alto | Negro sobre blanco (o al revés en oscuro), bordes de 2 px, todo por encima de 7:1 | Baja visión, pantallas al sol |
| Reducir animaciones | Detiene el spinner aunque el sistema no lo pida | Mareos, dificultades de atención |
| Restablecer | Vuelve a los valores por defecto | Todos |

**Es nativo, no un "overlay" de terceros.** Los widgets de accesibilidad que se
instalan con un script externo no arreglan los problemas de fondo y a veces
estorban a los lectores de pantalla; además, la política de seguridad de la
app sólo admite scripts propios. Aquí el panel complementa una base que ya
cumple WCAG 2.1 AA.

**Cómo funciona.** Cada opción pone un atributo en `<html>` (`data-text`,
`data-theme`, `data-contrast`, `data-motion`) y `style.css` reacciona a él. Se
recuerda sólo en ese navegador (`localStorage`, protegido con `try/catch` por
si está desactivado) y se aplica antes de pintar la página. El panel es un
desplegable accesible: el botón indica si está abierto (`aria-expanded`), al
abrirlo el foco va a su título, Esc lo cierra y devuelve el foco al botón, y
todo está traducido a es / en / zh.

---

## 3. Cambios del 2026-12-08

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
13. **Zoom, móvil y tamaño de los botones.** Medido en 6 pantallas (formulario,
    error, huecos, revisión, cita y cita cancelada) a 1280, 640 y 320 px:
    nunca hay desplazamiento horizontal ni elementos fuera de la pantalla, y
    nada medía menos de 24 px (nivel AA ya cumplido). Para llegar al nivel
    AAA (44 px) se subió la altura mínima de los botones de idioma (34 px), de
    los campos y desplegables (41-43 px) y del enlace de salto.
14. **Botón «Accesibilidad»** (§2): tamaño del texto, tema, contraste alto y
    reducir animaciones. Para que el tamaño escale, todos los tamaños de letra
    pasaron de píxeles a `rem`; la rejilla del formulario, la barra de pasos,
    los huecos y los datos de la cita se recolocan cuando el texto crece.
15. **Glosario en lenguaje claro.** Un único desplegable nativo (`<details>`)
    al final de la página, cerrado hasta que se pulsa: se abre con ratón o con
    Intro, el lector de pantalla anuncia si está abierto o cerrado y mide 44
    px. Dentro, cada palabra con su explicación. Además de las palabras del
    formulario explica las dos reglas de D2 que más pueden extrañar al
    paciente (carencia y autorización previa).

### Cambios del 2026-12-13: guardar la cita fuera de la página

16. **Añadir al calendario.** En la cita confirmada, el botón «Añadir al
    calendario» descarga un fichero `.ics` (RFC 5545) con la fecha y hora, el
    centro, la especialidad, el código y qué llevar. El fichero se genera en el
    navegador con lo que ya muestra la página: no se pide nada nuevo al
    servidor y no lleva ni el alias ni el número de póliza, porque los
    calendarios suelen sincronizarse y compartirse. Como una descarga no cambia
    nada en pantalla, se anuncia en la región de estado (4.1.3). Con la cita
    cancelada, el botón se desactiva.
17. **Imprimir.** El botón «Imprimir» abre la impresión del navegador con una
    hoja limpia: sólo la cita, sin botones, idiomas, barra de pasos, glosario
    ni pie, y siempre en negro sobre blanco, aunque en pantalla se haya elegido
    el tema oscuro o el contraste alto (`@media print`). Sirve a quien no usa
    el móvil para todo o necesita la cita en papel.
18. **Cambiar de idioma en cualquier pantalla.** En los huecos y en la cita
    confirmada, las etiquetas y la fecha se quedaban en el idioma anterior
    porque esas pantallas se construyen en JavaScript; ahora se vuelven a
    dibujar en el idioma nuevo, como ya pasaba en la revisión (3.1.2). Además,
    al cambiar de idioma con el teclado el foco caía al principio de la página;
    ahora se queda en el botón del idioma elegido (2.4.3).

---

## 4. Cómo se ha comprobado

**Pruebas automáticas (CI):** `tests/accessibility/test_static_a11y.py`, 39
pruebas con la biblioteca estándar que leen el HTML, el CSS, el JavaScript y
los catálogos: idioma declarado, enlace de salto, etiqueta en cada campo,
regiones de aviso, títulos enfocables, nombre traducido de la barra de pasos,
regla `[hidden]`, regla de movimiento reducido, contraste de todos los pares de
color en los dos temas y presencia de los ganchos de foco y error en `app.js` y que todos los
marcadores de los mensajes (`{last4}`…) se sustituyen, que la barra recorre
los cinco pasos, que elegir un hueco no lo reserva y que cancelar o borrar
los datos se anuncian como éxito y no como error, que la app instalada no fija la
orientación ni impide ampliar la página, y que la cita se puede añadir al
calendario sin alias ni póliza e imprimir sin los controles, y que cambiar de
idioma vuelve a dibujar la pantalla abierta sin perder el foco.

```bash
python -m unittest tests.accessibility.test_static_a11y -v
```

**Navegador:** recorrido automatizado con Chrome (Playwright) sobre la app en
marcha: 24 comprobaciones superadas (spinner oculto en reposo, foco al cambiar
de pantalla, paso actual, errores por campo de cliente y de servidor, nombre de
la barra en los tres idiomas, movimiento reducido y ningún error de
JavaScript). El script no está en el repositorio porque el proyecto no admite
dependencias externas.

**Zoom, móvil y tamaño de los botones:** las 6 pantallas medidas con Chrome a
1280 px, 640 px (zoom al 200 %) y 320 px (móvil o zoom al 400 %), 18 casos:
desplazamiento horizontal, elementos que se salen y tamaño de cada elemento
pulsable. Resultado: ningún desplazamiento, nada fuera de la pantalla y todos
los elementos pulsables de al menos 44×44 px.

**Botón «Accesibilidad»:** 30 comprobaciones en Chrome (abrir y cerrar con
ratón y con Esc, foco, cada opción y su efecto real en la página, combinaciones
con el modo oscuro del sistema, traducción, que se recuerda al recargar y que
«Restablecer» lo deja todo como estaba). Además se repitió la medición de las
18 combinaciones de pantalla y ancho con el texto al 150 %, con y sin contraste
alto: ningún desplazamiento horizontal, nada fuera de la pantalla y todos los
elementos pulsables de al menos 44×44 px.

**Glosario:** comprobaciones en Chrome (disponible en las 4 pantallas, cerrado
al cargar, se abre y se cierra con Intro, traducido, 44 px) y la
medición de las 18 combinaciones repetida con el texto normal y al 150 %.

**Calendario e impresión:** 46 comprobaciones en Chrome, en es, en y zh: texto
de los botones, 44 px, fichero `.ics` válido (líneas de 75 bytes como máximo,
CRLF, fecha de inicio, código de la cita, sin alias ni póliza), aviso de la
descarga, hoja impresa sin controles y en negro sobre blanco también con tema
oscuro y contraste alto, botón desactivado tras cancelar y ningún error de
JavaScript. Además, los dos botones medidos a 320, 640 y 1280 px con el texto
normal y al 150 %: dentro de la pantalla, sin desplazamiento horizontal y de al
menos 44 px.

**Cambio de idioma:** 16 comprobaciones en Chrome: con el teclado el foco se
queda en el botón de idioma; huecos, revisión y cita cambian etiquetas, fecha y
título al idioma nuevo, también con la cita cancelada; el calendario descargado
después sale en el idioma nuevo; ningún error de JavaScript.

**Recomendado antes de la demo (manual, 5 minutos):** recorrer el flujo sólo
con el teclado y, en macOS, con VoiceOver (Cmd+F5).

**Vista móvil en la demo:** se enseña con el modo dispositivo de Chrome
(Cmd+Opt+I y después Cmd+Shift+M; por ejemplo, iPhone 12), no con un móvil
real. Es la misma interfaz, ya medida a 320 px.

---

## 5. Límites conocidos

* No se ha probado con personas usuarias ni con lectores de pantalla de
  Windows (NVDA, JAWS).
* A 320 px la barra de pasos parte sus etiquetas en dos líneas ("2." /
  "Seguro"): se lee bien, pero es lo más apretado de la página.
* El contraste por defecto cumple AA (4,5:1); el nivel AAA (7:1) se consigue
  activando «Contraste alto».
* WCAG 1.4.8 (presentación visual, AAA) sólo se cubre en parte: hay control de
  tamaño, colores y contraste e interlineado de 1,5, pero las líneas pueden
  superar los 80 caracteres en pantallas anchas.
* El código de confirmación (`RDS-XXXXXX`) lo lee cada lector a su manera
  (letra a letra o en bloque).

---

## 6. Vista instalable y trabajo futuro

**Hecho (2026-12-09, aportación de D1 revisada por D4):** instalable mínimo,
con manifest, iconos, `theme-color`, áreas seguras del móvil y un *service
worker* que no guarda nada (ver `README.md` §3b). En la revisión se quitó
`orientation` del manifest, que bloqueaba la app instalada en vertical
(WCAG 1.3.4).

**Trabajo futuro:**

* **PWA completa:** guardar sólo la interfaz (nunca `/api`), pantalla de
  instalación propia y aviso claro sin conexión. Aun así no se podría pedir
  cita sin red, porque todo pasa por `/api`, y en un móvil real la instalación
  exige HTTPS.
* Auditoría con una herramienta automática (axe) y prueba con personas usuarias.
* Lectura en voz alta de los mensajes.
