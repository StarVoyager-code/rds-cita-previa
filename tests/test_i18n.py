"""Tests for the internationalisation layer.

The point of these tests is not "the strings look nice" but three structural
promises:

  1. the three catalogs have exactly the same keys (no half-translated UI);
  2. every domain error code has a message in every language, so the backend
     can always answer with a code and never with text;
  3. placeholders survive translation, because "{specialty}" losing its braces
     in one language is the classic i18n bug that only shows up on stage.
"""

from __future__ import annotations

import json
import re
import unittest

from app import i18n
from contracts.errors import CODES

PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


class CatalogIntegrityTest(unittest.TestCase):
    def test_all_supported_locales_have_a_catalog(self) -> None:
        self.assertEqual(set(i18n.available()), set(i18n.SUPPORTED_LOCALES))

    def test_catalogs_share_exactly_the_same_keys(self) -> None:
        reference = set(i18n.catalog(i18n.DEFAULT_LOCALE))
        self.assertTrue(reference)
        for locale in i18n.SUPPORTED_LOCALES:
            self.assertEqual(
                set(i18n.catalog(locale)),
                reference,
                f"locale {locale!r} does not translate the same key set",
            )

    def test_every_error_code_is_translated_everywhere(self) -> None:
        for locale in i18n.SUPPORTED_LOCALES:
            catalog = i18n.catalog(locale)
            missing = [code for code in CODES if f"error.{code}" not in catalog]
            self.assertEqual(missing, [], f"untranslated error codes in {locale!r}")

    def test_no_empty_translations(self) -> None:
        for locale in i18n.SUPPORTED_LOCALES:
            for key, value in i18n.catalog(locale).items():
                self.assertTrue(value.strip(), f"{locale}:{key} is empty")

    def test_placeholders_match_across_languages(self) -> None:
        reference = i18n.catalog(i18n.DEFAULT_LOCALE)
        for key, spanish in reference.items():
            expected = set(PLACEHOLDER.findall(spanish))
            for locale in i18n.SUPPORTED_LOCALES:
                if locale == i18n.DEFAULT_LOCALE:
                    continue
                found = set(PLACEHOLDER.findall(i18n.catalog(locale)[key]))
                self.assertEqual(
                    found, expected, f"{locale}:{key} drops or invents a placeholder"
                )


class NegotiationTest(unittest.TestCase):
    def test_defaults_to_spanish(self) -> None:
        self.assertEqual(i18n.negotiate(None), "es")
        self.assertEqual(i18n.negotiate(""), "es")

    def test_picks_a_supported_primary_tag(self) -> None:
        self.assertEqual(i18n.negotiate("zh-CN,zh;q=0.9,en;q=0.8"), "zh")
        self.assertEqual(i18n.negotiate("en-GB,en;q=0.9"), "en")
        self.assertEqual(i18n.negotiate("es-ES,es;q=0.9"), "es")

    def test_falls_back_when_nothing_is_supported(self) -> None:
        self.assertEqual(i18n.negotiate("fr-FR,de;q=0.8"), "es")

    def test_respects_quality_values(self) -> None:
        self.assertEqual(i18n.negotiate("en;q=0.2,zh;q=0.9"), "zh")


class RenderingTest(unittest.TestCase):
    def test_unknown_locale_falls_back_instead_of_failing(self) -> None:
        self.assertEqual(
            i18n.translate("fr", "app.title"), i18n.catalog("es")["app.title"]
        )

    def test_missing_key_is_visible_not_invented(self) -> None:
        self.assertEqual(i18n.translate("es", "no.such.key"), "no.such.key")
        self.assertIn(("es", "no.such.key"), i18n.missing_keys())

    def test_unknown_placeholder_is_left_alone(self) -> None:
        rendered = i18n.translate("en", "empty.refused", unknown="x")
        self.assertIn("{hospitals}", rendered)

    def test_error_message_renders_parameters(self) -> None:
        rendered = i18n.error_message(
            "es",
            "HOSPITAL_REFUSES_INSURER",
            {"hospital": "Clinica Ficticia Altamira", "provider": "Aseguradora Gamma Demo"},
        )
        self.assertIn("Clinica Ficticia Altamira", rendered)
        self.assertNotIn("{hospital}", rendered)

    def test_three_languages_produce_three_different_strings(self) -> None:
        rendered = {i18n.translate(locale, "result.heading") for locale in i18n.SUPPORTED_LOCALES}
        self.assertEqual(len(rendered), 3)


class LayoutBudgetTest(unittest.TestCase):
    """Longest-string guard: the UI must survive the wordiest language."""

    def test_chinese_is_not_the_longest_for_buttons(self) -> None:
        # Sanity check that the budget is measured on real data, not assumed.
        zh = i18n.catalog("zh")["button.cancel"]
        es = i18n.catalog("es")["button.cancel"]
        self.assertGreater(len(es), len(zh))

    def test_no_button_label_exceeds_the_budget(self) -> None:
        budget = 34
        for locale in i18n.SUPPORTED_LOCALES:
            for key, value in i18n.catalog(locale).items():
                if key.startswith("button."):
                    self.assertLessEqual(
                        len(value), budget, f"{locale}:{key} too long for the button row"
                    )


if __name__ == "__main__":
    unittest.main()
