import tempfile
import unittest
from pathlib import Path

from contentgen.model.project import AttrSource, AttrState
from contentgen.reader.styles import read_styles, resolve_attribute
from contentgen.xmlio.parser import ANDROID, QName, parse


class TestStyles(unittest.TestCase):
    def _parse_styles(self, xml_content: str):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "styles.xml"
            p.write_text(xml_content, encoding="utf-8")
            return read_styles([parse(p)])

    def _parse_el(self, xml_content: str):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "el.xml"
            p.write_text(xml_content, encoding="utf-8")
            return parse(p).root

    def test_parent_with_style_prefix_and_whitespace_strip(self):
        sidx = self._parse_styles(
            """<resources>
                <style name="Base">
                    <item name="android:maxLines">
                        2
                    </item>
                </style>
                <style name="Child" parent="@style/Base" />
            </resources>"""
        )
        el = self._parse_el(
            '<TextView xmlns:android="http://schemas.android.com/apk/res/android" style="@style/Child" />'
        )
        attr = resolve_attribute(el, QName(ANDROID, "maxLines"), sidx)
        self.assertEqual(attr.state, AttrState.PRESENT)
        self.assertEqual(attr.value, "2")
        self.assertEqual(attr.source, AttrSource.STYLE)

    def test_implicit_dot_parent_external_returns_unresolved(self):
        sidx = self._parse_styles(
            """<resources>
                <style name="Widget.MaterialComponents.Button.MiBoton">
                    <item name="android:maxLines">1</item>
                </style>
            </resources>"""
        )
        el = self._parse_el(
            '<Button xmlns:android="http://schemas.android.com/apk/res/android" '
            'style="@style/Widget.MaterialComponents.Button.MiBoton" />'
        )
        max_lines = resolve_attribute(el, QName(ANDROID, "maxLines"), sidx)
        self.assertEqual(max_lines.state, AttrState.PRESENT)
        self.assertEqual(max_lines.source, AttrSource.STYLE)

        ellipsize = resolve_attribute(el, QName(ANDROID, "ellipsize"), sidx)
        self.assertEqual(ellipsize.state, AttrState.UNRESOLVED)

    def test_explicit_empty_parent_cuts_inheritance_and_returns_absent(self):
        sidx = self._parse_styles(
            """<resources>
                <style name="Base">
                    <item name="android:ellipsize">end</item>
                </style>
                <style name="Base.Isolated" parent="" />
            </resources>"""
        )
        el = self._parse_el(
            '<TextView xmlns:android="http://schemas.android.com/apk/res/android" '
            'style="@style/Base.Isolated" />'
        )
        ellipsize = resolve_attribute(el, QName(ANDROID, "ellipsize"), sidx)
        self.assertEqual(ellipsize.state, AttrState.ABSENT)

    def test_text_appearance_precedence_with_text_all_caps(self):
        sidx = self._parse_styles(
            """<resources>
                <style name="CapsStyle" parent="">
                    <item name="android:textAllCaps">true</item>
                </style>
                <style name="WithTAOnly" parent="">
                    <item name="android:textAppearance">@style/TextAppearance.Body</item>
                </style>
            </resources>"""
        )
        # Elemento con textAppearance + estilo que define textAllCaps -> PRESENT desde STYLE
        el_caps = self._parse_el(
            '<TextView xmlns:android="http://schemas.android.com/apk/res/android" '
            'android:textAppearance="@style/TextAppearance.Body" style="@style/CapsStyle" />'
        )
        res_caps = resolve_attribute(el_caps, QName(ANDROID, "textAllCaps"), sidx, is_text_all_caps=True)
        self.assertEqual(res_caps.state, AttrState.PRESENT)
        self.assertEqual(res_caps.value, "true")
        self.assertEqual(res_caps.source, AttrSource.STYLE)

        # Estilo con textAppearance sin textAllCaps en ningun nivel -> UNRESOLVED
        el_ta = self._parse_el(
            '<TextView xmlns:android="http://schemas.android.com/apk/res/android" style="@style/WithTAOnly" />'
        )
        res_ta = resolve_attribute(el_ta, QName(ANDROID, "textAllCaps"), sidx, is_text_all_caps=True)
        self.assertEqual(res_ta.state, AttrState.UNRESOLVED)

    def test_cycle_detection_returns_unresolved(self):
        sidx = self._parse_styles(
            """<resources>
                <style name="A" parent="B" />
                <style name="B" parent="A" />
            </resources>"""
        )
        el = self._parse_el(
            '<TextView xmlns:android="http://schemas.android.com/apk/res/android" style="@style/A" />'
        )
        attr = resolve_attribute(el, QName(ANDROID, "maxLines"), sidx)
        self.assertEqual(attr.state, AttrState.UNRESOLVED)


if __name__ == "__main__":
    unittest.main()
