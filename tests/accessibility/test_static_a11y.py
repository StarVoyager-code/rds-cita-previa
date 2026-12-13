"""Accessibility guards for the single-page interface (WCAG 2.1 AA).

They read app/static/* and app/i18n/* as files, with the standard library only,
so they run in CI without a browser. They do not replace a manual check with
the keyboard and a screen reader (ACCESIBILIDAD.md, "Cómo se ha comprobado");
they make sure nobody silently removes what that check relies on.

    python -m unittest tests.accessibility.test_static_a11y -v
"""

from __future__ import annotations

import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "app" / "static"
LOCALES = ("es", "en", "zh")


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str | None], parent: "_Node | None") -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[_Node] = []

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


class _TreeBuilder(HTMLParser):
    VOID = {"meta", "link", "input", "br", "img", "hr", "source", "area", "base", "col", "wbr"}

    def __init__(self) -> None:
        super().__init__()
        self.root = _Node("#document", {}, None)
        self.current = self.root

    def handle_starttag(self, tag, attrs):
        node = _Node(tag, dict(attrs), self.current)
        self.current.children.append(node)
        if tag not in self.VOID:
            self.current = node

    def handle_endtag(self, tag):
        node = self.current
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.current = node.parent


def _page() -> _Node:
    builder = _TreeBuilder()
    builder.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    return builder.root


def _by_id(root: _Node, element_id: str) -> _Node | None:
    return next((n for n in root.walk() if n.attrs.get("id") == element_id), None)


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(a: str, b: str) -> float:
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _variables(css: str, selector: str) -> dict[str, str]:
    """Colour variables declared in the rule whose selector is exactly ``selector``."""
    block = re.search(re.escape(selector) + r"\s*\{(.*?)\}", css, re.S)
    if block is None:
        return {}
    return dict(re.findall(r"--([a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;", block.group(1)))


def _palettes(css: str) -> dict[str, dict[str, str]]:
    """Every theme a patient can end up with: system or chosen, normal or high contrast."""
    light = _variables(css, ":root")
    dark = dict(light, **_variables(css, 'html[data-theme="dark"]'))
    return {
        "claro": light,
        "oscuro": dark,
        "contraste alto claro": dict(light, **_variables(css, 'html[data-contrast="high"]')),
        "contraste alto oscuro": dict(dark, **_variables(css, 'html[data-contrast="high"][data-theme="dark"]')),
    }


TEXT_PAIRS = (
    ("ink", "card"), ("ink", "bg"), ("muted", "card"), ("muted", "bg"),
    ("accent-ink", "accent"), ("accent", "card"), ("accent", "bg"), ("danger", "card"),
    ("danger", "bg"), ("warn-ink", "warn-bg"),
)


class PageStructureTest(unittest.TestCase):
    def setUp(self) -> None:
        self.page = _page()

    def test_page_declares_its_language(self) -> None:  # WCAG 3.1.1
        html = next(n for n in self.page.walk() if n.tag == "html")
        self.assertTrue(html.attrs.get("lang"))

    def test_skip_link_is_first_and_points_to_the_form(self) -> None:  # WCAG 2.4.1
        body = next(n for n in self.page.walk() if n.tag == "body")
        first_link = next(n for n in body.walk() if n.tag == "a")
        target = (first_link.attrs.get("href") or "").lstrip("#")
        self.assertIn("skip", first_link.attrs.get("class", ""))
        self.assertIsNotNone(_by_id(self.page, target), f"skip link target #{target} missing")

    def test_every_form_control_has_a_label(self) -> None:  # WCAG 1.3.1 / 3.3.2 / 4.1.2
        label_for = {n.attrs.get("for") for n in self.page.walk() if n.tag == "label"}
        for node in self.page.walk():
            if node.tag not in {"input", "select", "textarea"}:
                continue
            labelled = (
                any(a.tag == "label" for a in node.ancestors())
                or node.attrs.get("id") in label_for
                or node.attrs.get("aria-label")
                or node.attrs.get("aria-labelledby")
            )
            self.assertTrue(labelled, f"<{node.tag} id={node.attrs.get('id')}> has no label")

    def test_errors_and_progress_are_announced(self) -> None:  # WCAG 4.1.3
        self.assertEqual(_by_id(self.page, "banner").attrs.get("role"), "alert")
        self.assertEqual(_by_id(self.page, "busy").attrs.get("aria-live"), "polite")

    def test_successes_have_their_own_status_region(self) -> None:  # WCAG 4.1.3
        status = _by_id(self.page, "status")
        self.assertIsNotNone(status, "no status region for successes")
        self.assertEqual(status.attrs.get("role"), "status")
        self.assertNotIn("hidden", status.attrs, "a hidden live region is not announced reliably")

    def test_view_headings_can_receive_focus(self) -> None:  # WCAG 2.4.3
        for view in ("view-form", "view-slots", "view-confirm", "view-done"):
            section = _by_id(self.page, view)
            heading = next(n for n in section.walk() if n.tag == "h2")
            self.assertEqual(heading.attrs.get("tabindex"), "-1", view)

    def test_display_preferences_panel(self) -> None:  # WCAG 4.1.2 / 1.4.4 / 1.4.6
        toggle = _by_id(self.page, "a11y-toggle")
        self.assertEqual(toggle.tag, "button")
        self.assertEqual(toggle.attrs.get("aria-expanded"), "false")
        self.assertEqual(toggle.attrs.get("aria-controls"), "a11y-panel")
        panel = _by_id(self.page, "a11y-panel")
        self.assertIn("hidden", panel.attrs)
        self.assertEqual(panel.attrs.get("aria-labelledby"), "a11y-title")
        self.assertEqual(_by_id(self.page, "a11y-title").attrs.get("tabindex"), "-1")
        radios = {}
        for node in panel.walk():
            if node.tag == "input" and node.attrs.get("type") == "radio":
                radios.setdefault(node.attrs.get("name"), []).append(node.attrs.get("value"))
        self.assertEqual(radios, {"a11y-text": ["", "lg", "xl"], "a11y-theme": ["", "light", "dark"]})
        for checkbox in ("a11y-contrast", "a11y-motion"):
            self.assertEqual(_by_id(self.page, checkbox).attrs.get("type"), "checkbox")

    def test_plain_language_help_is_always_visible(self) -> None:  # WCAG 3.1.3 / 3.2.6
        help_box = _by_id(self.page, "help")
        self.assertIsNotNone(help_box, "no plain-language help")
        self.assertNotIn("hidden", help_box.attrs)
        self.assertFalse(any(a.attrs.get("id", "").startswith("view-") for a in help_box.ancestors()),
                         "the help must not live inside one screen: same place on every screen")
        details = [n for n in help_box.walk() if n.tag == "details"]
        self.assertEqual(len(details), 1, "one collapsible block")
        self.assertNotIn("open", details[0].attrs, "closed until the patient asks for it")
        summary = next(n for n in details[0].children if n.tag == "summary")
        self.assertEqual(summary.attrs.get("data-i18n"), "help.title")
        terms = [n.attrs.get("data-i18n") for n in help_box.walk() if n.tag == "dt"]
        for term in ("help.waiting.term", "help.auth.term", "help.policy.term", "help.window.term"):
            self.assertIn(term, terms)

    def test_every_text_key_of_the_page_is_translated(self) -> None:  # WCAG 3.1.2
        keys = {n.attrs.get(a) for n in self.page.walk() for a in ("data-i18n", "data-i18n-label") if n.attrs.get(a)}
        for locale in LOCALES:
            catalog = json.loads((ROOT / "app" / "i18n" / f"{locale}.json").read_text(encoding="utf-8"))
            missing = sorted(k for k in keys if not catalog.get(k))
            self.assertEqual(missing, [], f"{locale}: untranslated keys in index.html")

    def test_progress_label_is_translated(self) -> None:  # WCAG 3.1.2 / 4.1.2
        steps = _by_id(self.page, "steps")
        key = steps.attrs.get("data-i18n-label")
        self.assertTrue(key, "the progress bar needs a translatable accessible name")
        for locale in LOCALES:
            catalog = json.loads((ROOT / "app" / "i18n" / f"{locale}.json").read_text(encoding="utf-8"))
            self.assertTrue(catalog.get(key), f"{locale}: missing {key}")


class StylesheetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.css = (STATIC / "style.css").read_text(encoding="utf-8")

    def test_hidden_attribute_always_hides(self) -> None:  # the forever-spinning spinner
        self.assertRegex(self.css, r"\[hidden\]\s*\{\s*display:\s*none\s*!important;?\s*\}")

    def test_invalid_field_is_visible(self) -> None:  # WCAG 3.3.1
        self.assertRegex(self.css, r'input\[aria-invalid="true"\][^{]*\{[^}]*border-color')

    def test_small_controls_reach_44px(self) -> None:  # WCAG 2.5.5 (AAA) / 2.5.8 (AA)
        # Measured in a browser (ACCESIBILIDAD.md): everything else is already
        # taller than 44 px; these three rules are what got the rest there.
        for selector in (r"\.langs button", r"input, select", r"\.skip:focus", r"\.help summary"):
            block = re.search(selector + r"\s*\{([^}]*)\}", self.css)
            self.assertIsNotNone(block, selector)
            self.assertIn("min-height: 44px", block.group(1), selector)

    def test_reduced_motion_stops_the_spinner(self) -> None:  # WCAG 2.3.3 / 2.2.2
        block = re.search(r"prefers-reduced-motion:\s*reduce\)\s*\{(.*?)\}\s*\}", self.css, re.S)
        self.assertIsNotNone(block, "no prefers-reduced-motion rule")
        self.assertIn("animation: none", block.group(1))

    def test_text_contrast_meets_aa_in_every_theme(self) -> None:  # WCAG 1.4.3
        for theme, colours in _palettes(self.css).items():
            self.assertTrue(colours, f"no colour variables found for the {theme} theme")
            for fg, bg in TEXT_PAIRS:
                ratio = _contrast(colours[fg], colours[bg])
                self.assertGreaterEqual(ratio, 4.5, f"{theme}: --{fg} on --{bg} is {ratio:.2f}:1")

    def test_high_contrast_reaches_aaa(self) -> None:  # WCAG 1.4.6 (AAA): 7:1
        palettes = _palettes(self.css)
        for theme in ("contraste alto claro", "contraste alto oscuro"):
            for fg, bg in TEXT_PAIRS:
                ratio = _contrast(palettes[theme][fg], palettes[theme][bg])
                self.assertGreaterEqual(ratio, 7.0, f"{theme}: --{fg} on --{bg} is {ratio:.2f}:1")

    def test_system_and_chosen_dark_themes_are_the_same(self) -> None:
        # The dark palette is written twice (system setting and "Dark" button);
        # this keeps the two copies from drifting apart.
        self.assertEqual(_variables(self.css, ':root:not([data-theme="light"])'),
                         _variables(self.css, 'html[data-theme="dark"]'))
        self.assertEqual(_variables(self.css, 'html[data-contrast="high"]:not([data-theme="light"])'),
                         _variables(self.css, 'html[data-contrast="high"][data-theme="dark"]'))

    def test_font_sizes_follow_the_text_size(self) -> None:  # WCAG 1.4.4
        self.assertIsNone(re.search(r"font-size:\s*[\d.]+px", self.css), "font sizes must be in rem")
        self.assertIn("font: 1rem/1.5", self.css)
        self.assertRegex(self.css, r'html\[data-text="lg"\]\s*\{\s*font-size:\s*125%')
        self.assertRegex(self.css, r'html\[data-text="xl"\]\s*\{\s*font-size:\s*150%')

    def test_reduce_motion_can_also_be_chosen(self) -> None:  # WCAG 2.3.3
        self.assertRegex(self.css, r'html\[data-motion="reduce"\] \.spinner\s*\{\s*animation:\s*none')


class ScriptHooksTest(unittest.TestCase):
    """The behaviours ACCESIBILIDAD.md promises must still be in app.js."""

    def setUp(self) -> None:
        self.js = (STATIC / "app.js").read_text(encoding="utf-8")

    def test_view_change_moves_the_focus(self) -> None:  # WCAG 2.4.3
        show = re.search(r"function show\(view\)\s*\{(.*?)\n\}", self.js, re.S).group(1)
        self.assertIn(".focus()", show)

    def test_current_step_is_exposed(self) -> None:  # WCAG 1.3.1
        self.assertIn("aria-current", self.js)

    def test_every_step_of_the_bar_is_reached(self) -> None:  # WCAG 1.3.1 / 3.3.4
        # The bar promises five steps; none may be skipped (step 4 is the
        # review screen where nothing is booked until the patient confirms).
        for step in range(1, 6):
            self.assertIn(f"setPhase({step})", self.js, f"step {step} is never shown")

    def test_language_switch_keeps_the_focus(self) -> None:  # WCAG 2.4.3
        body = self.js[self.js.index("async function switchLang"):self.js.index("function renderLangs")]
        self.assertIn("$('langs').contains(document.activeElement)", body)
        self.assertIn("pressed.focus()", body)

    def test_language_switch_redraws_the_screen_on_view(self) -> None:  # WCAG 3.1.2
        # Slots, review and appointment are built in JavaScript: a language
        # switch must redraw them, or labels and dates stay in the old language.
        body = self.js[self.js.index("async function switchLang"):self.js.index("function renderLangs")]
        for redraw in ("fillSlots(store.match)", "renderConfirmDetails(store.selected)",
                       "fillAppointment(store.appointment)"):
            self.assertIn(redraw, body)

    def test_cancel_and_delete_report_success_as_status(self) -> None:  # WCAG 4.1.3
        for function in ("cancelAppointment", "deleteData"):
            body = re.search(rf"async function {function}\(\)\s*\{{(.*?)\n\}}", self.js, re.S).group(1)
            self.assertIn("showStatus(", body, function)
            self.assertNotIn("showBanner(", body, f"{function} must not show a success as an error")
        self.assertIn("result.heading_cancelled", self.js)

    def test_taken_alias_sends_the_patient_back_to_the_field(self) -> None:  # WCAG 3.3.1
        # ALIAS_TAKEN only arrives on "Confirm appointment"; the form (and the
        # alias field) must be shown again before the error marks the field.
        book = re.search(r"async function book\(candidate\)\s*\{(.*?)\n\}", self.js, re.S).group(1)
        handler = re.search(r"'ALIAS_TAKEN'\)\s*\{(.*?)\}", book, re.S)
        self.assertIsNotNone(handler, "book() does not handle ALIAS_TAKEN")
        self.assertIn("show('view-form')", handler.group(1))

    def test_every_validated_field_has_its_own_message(self) -> None:  # WCAG 3.3.3
        # Fields the server can reject with VALIDATION_ERROR (booking.py) plus the
        # ones the browser checks itself must each say how to fix them.
        booking = (ROOT / "app" / "services" / "booking.py").read_text(encoding="utf-8")
        fields = set(re.findall(r'"field":\s*"([a-z_]+)"', booking))
        fields |= set(re.findall(r'_(?:text|int)\(payload,\s*"([a-z_]+)"\)', booking))
        fields |= {"alias", "birth_year", "insurance"}  # checked in the browser (readForm)
        # Only fields that are on the form: other endpoints validate their own.
        form_ids = {n.attrs.get("id") for n in _page().walk() if n.tag in {"input", "select"}}
        fields &= form_ids
        self.assertTrue({"alias", "birth_year", "city", "insurance"} <= fields, fields)
        for locale in LOCALES:
            catalog = json.loads((ROOT / "app" / "i18n" / f"{locale}.json").read_text(encoding="utf-8"))
            for field in sorted(fields):
                self.assertTrue(catalog.get(f"error.field.{field}"), f"{locale}: no message for {field}")
        self.assertIn("error.field.", self.js)

    def test_form_has_no_silent_defaults(self) -> None:  # WCAG 3.3.2 / 3.3.4
        # City and specialty start on "choose an option" and are checked before
        # sending; the policy field is limited to the longest valid number.
        self.assertIn("t('form.choose')", self.js)
        checked = re.search(r"\[([^\]]*)\]\.find\(\(id\) => !intake\[id\]\)", self.js).group(1)
        for field in ("alias", "birth_year", "city", "specialty", "insurance"):
            self.assertIn(f"'{field}'", checked)
        insurance = _by_id(_page(), "insurance")
        self.assertEqual(insurance.attrs.get("maxlength"), "19")

    def test_policy_and_slot_errors_point_to_their_field(self) -> None:  # WCAG 3.3.1
        table = re.search(r"const FIELD_BY_CODE = \{(.*?)\};", self.js, re.S).group(1)
        for code, field in (("SPECIALTY_NOT_COVERED", "specialty"), ("NO_SLOTS_AVAILABLE", "window_days"),
                            ("POLICY_NOT_ACTIVE", "insurance"), ("UNKNOWN_POLICY", "insurance")):
            self.assertRegex(table, rf"{code}:\s*'{field}'")

    def test_mark_is_cleared_when_the_field_is_edited(self) -> None:  # WCAG 3.3.1
        self.assertIn("addEventListener('input', clearFieldError)", self.js)

    def test_display_preferences_are_remembered_safely(self) -> None:
        self.assertIn("PREFS_KEY", self.js)
        save = re.search(r"function savePrefs\(prefs\)\s*\{(.*?)\n\}", self.js, re.S).group(1)
        self.assertIn("try", save, "localStorage can throw (private mode)")
        self.assertIn("applyPrefs(loadPrefs());", self.js, "applied before boot, no flash")
        self.assertIn("'Escape'", self.js, "Esc closes the panel")

    def test_choosing_a_slot_does_not_book_it(self) -> None:  # WCAG 3.3.4
        slot_click = re.search(r"button\.addEventListener\('click', \(\) => (\w+)\(candidate\)\)", self.js)
        self.assertEqual(slot_click.group(1), "selectSlot")

    def test_field_errors_are_marked_and_linked(self) -> None:  # WCAG 3.3.1
        self.assertIn("aria-invalid", self.js)
        self.assertIn("aria-describedby", self.js)

    def test_every_message_placeholder_is_filled_in(self) -> None:  # WCAG 3.3.1
        # An error is only identified if its text is complete: a placeholder
        # the renderer cannot match ({last4}) reaches the patient as is.
        pattern = re.search(r"template\.replace\(/(.+?)/g", self.js).group(1)
        renderer = re.compile(pattern.replace("\\{", "{").replace("\\}", "}"))
        for locale in LOCALES:
            catalog = json.loads((ROOT / "app" / "i18n" / f"{locale}.json").read_text(encoding="utf-8"))
            for key, text in catalog.items():
                for placeholder in re.findall(r"\{[^{}]+\}", text):
                    self.assertRegex(placeholder, renderer, f"{locale}:{key} {placeholder}")


class AppointmentOutputTest(unittest.TestCase):
    """The confirmed appointment can be kept outside the page: calendar and paper."""

    def setUp(self) -> None:
        self.html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.css = (STATIC / "style.css").read_text(encoding="utf-8")

    def test_done_view_offers_calendar_and_print(self) -> None:  # WCAG 4.1.2
        done = self.html[self.html.index('id="view-done"'):self.html.index("</section>", self.html.index('id="view-done"'))]
        for button, key in (("add-calendar", "button.calendar"), ("print-appt", "button.print")):
            self.assertRegex(done, rf'<button type="button"[^>]*id="{button}"[^>]*data-i18n="{key}"')
        self.assertIn("text/calendar", self.js)
        self.assertIn("window.print()", self.js)
        self.assertIn("showStatus(t('status.calendar'))", self.js)  # WCAG 4.1.3: the download is announced

    def test_calendar_file_carries_no_alias_and_no_policy(self) -> None:  # privacy
        body = self.js[self.js.index("function buildIcs"):self.js.index("function downloadCalendar")]
        for forbidden in ("patient_alias", "alias", "insurance", "intake"):
            self.assertNotIn(forbidden, body)

    def test_print_sheet_keeps_only_the_appointment(self) -> None:
        block = self.css[self.css.index("@media print"):]
        for selector in (".tools", ".a11y-panel", ".steps", ".actions", ".help", "footer"):
            self.assertIn(selector, block)


class InstalledAppTest(unittest.TestCase):
    """The installable view (manifest, viewport) must not undo the accessibility work."""

    def test_installed_app_does_not_lock_the_orientation(self) -> None:  # WCAG 1.3.4
        # A tablet fixed to a wheelchair may only be usable in landscape: the
        # installed app follows the device instead of forcing portrait.
        manifest = json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertIn(manifest.get("orientation", "any"), ("any", "natural"))

    def test_page_can_still_be_zoomed(self) -> None:  # WCAG 1.4.4
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        viewport = re.search(r'<meta name="viewport" content="([^"]*)"', html).group(1)
        self.assertNotIn("user-scalable=no", viewport.replace(" ", ""))
        self.assertNotIn("maximum-scale", viewport)


if __name__ == "__main__":
    unittest.main()
