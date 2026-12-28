import tempfile
import unittest
from pathlib import Path

from contentgen.model.project import PlaceholderType
from contentgen.reader.strings import _clean_android_string, _extract_placeholders, read_strings
from contentgen.xmlio.parser import parse


class TestStrings(unittest.TestCase):
    def test_read_strings_ignores_non_string_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            strings_xml = p / "cadenitas.xml"
            strings_xml.write_text(
                """<resources>
                    <string name="hello">Hola</string>
                    <color name="primary">#FFFFFF</color>
                    <dimen name="padding">16dp</dimen>
                </resources>""",
                encoding="utf-8",
            )
            styles_xml = p / "styles.xml"
            styles_xml.write_text(
                """<resources>
                    <style name="AppTheme.Input">
                        <item name="android:maxLines">1</item>
                    </style>
                </resources>""",
                encoding="utf-8",
            )
            idx = read_strings([parse(strings_xml), parse(styles_xml)])
            self.assertEqual(list(idx.keys()), ["hello"])
            self.assertEqual(idx["hello"].value, "Hola")

    def test_placeholders_avoid_false_positives(self):
        self.assertEqual(_extract_placeholders("50% de descuento"), ())
        self.assertEqual(_extract_placeholders("100%% seguro"), ())
        self.assertEqual(_extract_placeholders("100% gratis y 100% seguro"), ())

        phs = _extract_placeholders("Hola %1$s, tienes %2$d mensajes (%.2f%%)")
        self.assertEqual(
            [p.type for p in phs],
            [PlaceholderType.TEXT, PlaceholderType.INTEGER, PlaceholderType.DECIMAL],
        )

    def test_clean_android_string_quotes_escapes_and_angles(self):
        self.assertEqual(_clean_android_string('"hola" "mundo"'), "hola mundo")
        self.assertEqual(_clean_android_string('"  con espacios  "'), "  con espacios  ")
        self.assertEqual(_clean_android_string('Hola \\"mundo\\"'), 'Hola "mundo"')
        # Escape \\n no debe reinterpretarse como salto de linea
        self.assertEqual(_clean_android_string(r"\\n"), r"\n")
        self.assertEqual(_clean_android_string('a\\\\"b"'), "a\\b")
        self.assertEqual(_clean_android_string("a < b y c > d"), "a < b y c > d")
        self.assertEqual(_clean_android_string("<b>Hola</b>"), "Hola")


if __name__ == "__main__":
    unittest.main()
