import tempfile
import unittest
from pathlib import Path

from contentgen.model.project import (
    AttrSource,
    AttrState,
    Family,
    LabelKind,
    OverwriteLevel,
    PreviewKind,
    Reason,
)
from contentgen.reader.classes import resolve_element_class
from contentgen.reader.fields import ReaderEnv, build_field
from contentgen.reader.labels import attach_labels
from contentgen.reader.layouts import scan_layout
from contentgen.reader.stage import run_reader_stage
from contentgen.reader.strings import read_strings
from contentgen.reader.styles import read_styles
from contentgen.xmlio.parser import parse


class TestLayoutsFieldsLabels(unittest.TestCase):
    def test_generic_view_is_lowercase_only(self):
        self.assertEqual(resolve_element_class("view", "com.example.CustomEdit"), "com.example.CustomEdit")
        self.assertEqual(resolve_element_class("View", "com.example.CustomEdit"), "View")

    def test_text_input_layout_not_a_field_and_attrs_resolved_properly(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            strings_xml = p / "strings.xml"
            strings_xml.write_text(
                """<resources>
                    <string name="email_hint">Correo electronico</string>
                    <string name="email_desc">Campo de correo</string>
                    <string name="lbl_text">Etiqueta correo</string>
                </resources>""",
                encoding="utf-8",
            )
            styles_xml = p / "styles.xml"
            styles_xml.write_text(
                """<resources>
                    <style name="DisabledStyle" parent="">
                        <item name="android:enabled">false</item>
                        <item name="android:maxLength">50</item>
                    </style>
                </resources>""",
                encoding="utf-8",
            )
            layout_xml = p / "activity_form.xml"
            layout_xml.write_text(
                """<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
                    xmlns:tools="http://schemas.android.com/tools"
                    xmlns:app="http://schemas.android.com/apk/res-auto">
                    <include layout="@layout/header" />
                    <TextView
                        android:text="@string/lbl_text"
                        android:labelFor="@id/et_email" />
                    <com.google.android.material.textfield.TextInputLayout
                        android:id="@+id/til_email"
                        android:hint="@string/email_hint">
                        <com.google.android.material.textfield.TextInputEditText
                            android:id="@+id/et_email"
                            style="@style/DisabledStyle"
                            android:contentDescription="@string/email_desc"
                            android:text="@{vm.email}"
                            tools:text="@tools:sample/full_names"
                            android:maxLines="@integer/max_lines"
                            android:textAllCaps="@bool/use_caps" />
                    </com.google.android.material.textfield.TextInputLayout>
                    <TextView
                        android:id="@android:id/text1"
                        android:text="Titulo" />
                    <EditText
                        android:id="@+id/et_second"
                        android:maxLength="@integer/max_len" />
                </LinearLayout>""",
                encoding="utf-8",
            )

            doc = parse(layout_xml)
            scan = scan_layout(doc)
            self.assertEqual(scan.includes, ("header",))
            tags = [n.tag for n, _, _ in scan.candidates]
            self.assertEqual(
                tags,
                [
                    "com.google.android.material.textfield.TextInputEditText",
                    "TextView",
                    "EditText",
                ],
            )
            self.assertEqual(scan.text_elements_without_id_count, 1)

            env = ReaderEnv(
                namespace="com.test",
                strings=read_strings([parse(strings_xml)]),
                styles=read_styles([parse(styles_xml)]),
            )
            fields = [
                build_field(n, fam, doc, env, parent)
                for n, parent, fam in scan.candidates
            ]
            fields = list(attach_labels(tuple(fields), doc, env))

            et_email, tv_framework, et_second = fields

            self.assertIsNotNone(et_email.hint)
            assert et_email.hint is not None
            self.assertEqual(et_email.hint.value, "Correo electronico")
            self.assertTrue(et_email.hint.from_container)
            self.assertEqual(et_email.content_description, "Campo de correo")
            # PreviewText SAMPLE guarda el nombre del conjunto de datos sin @tools:sample/
            self.assertIsNotNone(et_email.preview_text)
            assert et_email.preview_text is not None
            self.assertEqual(et_email.preview_text.kind, PreviewKind.SAMPLE)
            self.assertEqual(et_email.preview_text.value, "full_names")

            # android:enabled NO se resuelve desde estilos -> sigue editable=True
            self.assertTrue(et_email.editable)
            self.assertEqual(et_email.max_length.state, AttrState.PRESENT)
            self.assertEqual(et_email.max_length.value, 50)
            self.assertEqual(et_email.max_length.source, AttrSource.STYLE)

            self.assertEqual(et_email.max_lines.state, AttrState.UNRESOLVED)
            self.assertEqual(et_email.all_caps.state, AttrState.UNRESOLVED)
            self.assertEqual(et_second.max_length.state, AttrState.UNRESOLVED)

            self.assertEqual(et_email.overwrite.level, OverwriteLevel.CERTAIN)
            self.assertEqual(
                et_email.overwrite.reasons,
                (Reason.DATA_BINDING, Reason.PREVIEW_TEXT),
            )

            self.assertEqual(len(et_email.labels), 1)
            self.assertEqual(et_email.labels[0].kind, LabelKind.DECLARED)
            self.assertIsNone(et_email.labels[0].resource_name)
            self.assertEqual(et_email.labels[0].text, "Etiqueta correo")

            self.assertEqual(tv_framework.key.resource_name, "android:id/text1")
            self.assertEqual(tv_framework.labels, ())
            self.assertEqual(len(et_second.labels), 1)
            self.assertEqual(et_second.labels[0].kind, LabelKind.ADJACENT)
            self.assertEqual(et_second.labels[0].resource_name, "android:id/text1")

    def test_custom_unknown_views_detect_app_tools_autofill_and_style_attrs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "app"
            (app / "src" / "main" / "res" / "layout").mkdir(parents=True)
            (app / "src" / "main" / "res" / "values").mkdir(parents=True)
            (app / "build.gradle").write_text("android { namespace 'com.custom' }", encoding="utf-8")
            (app / "src" / "main" / "res" / "values" / "styles.xml").write_text(
                """<resources>
                    <style name="CustomInputStyle" parent="">
                        <item name="android:inputType">textEmailAddress</item>
                    </style>
                </resources>""",
                encoding="utf-8",
            )
            (app / "src" / "main" / "res" / "layout" / "custom.xml").write_text(
                """<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"
                    xmlns:app="http://schemas.android.com/apk/res-auto"
                    xmlns:tools="http://schemas.android.com/tools">
                    <ImageView android:id="@+id/iv_logo" android:contentDescription="Logo" />
                    <com.custom.WidgetA android:id="@+id/wa" app:hint="Hint App" />
                    <com.custom.WidgetB android:id="@+id/wb" tools:text="Ejemplo" />
                    <com.custom.WidgetC android:id="@+id/wc" style="@style/CustomInputStyle" />
                </LinearLayout>""",
                encoding="utf-8",
            )

            model = run_reader_stage(project_root=root)
            ids = [f.key.resource_name for f in model.fields]
            self.assertEqual(ids, ["com.custom:id/wa", "com.custom:id/wb", "com.custom:id/wc"])
            self.assertTrue(all(f.family == Family.UNKNOWN for f in model.fields))
            assert model.fields[0].hint is not None
            self.assertEqual(model.fields[0].hint.value, "Hint App")
            self.assertEqual(model.fields[2].input_type.value, ("textEmailAddress",))
            self.assertEqual(model.counts.attributes_resolved_from_styles, 1)

    def test_labels_nearest_adjacent_priority_constraint_first_and_no_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            layout_xml = p / "activity_constraints.xml"
            layout_xml.write_text(
                """<androidx.constraintlayout.widget.ConstraintLayout
                    xmlns:android="http://schemas.android.com/apk/res/android"
                    xmlns:app="http://schemas.android.com/apk/res-auto">
                    <TextView
                        android:id="@+id/parent"
                        android:text="Falso parent" />
                    <TextView
                        android:id="@+id/lbl_start"
                        android:text="Etiqueta Start" />
                    <TextView
                        android:id="@+id/lbl_top"
                        android:text="Etiqueta Top" />
                    <EditText
                        android:id="@+id/et_constrained"
                        app:layout_constraintStart_toEndOf="@id/lbl_start"
                        app:layout_constraintTop_toBottomOf="@id/lbl_top" />

                    <TextView android:text="Nombre sin id" />
                    <ImageView android:id="@+id/iv_icon" />
                    <EditText android:id="@+id/et_name" />

                    <TextView android:text="Apellidos sin id" />
                    <EditText android:id="@+id/et_surname" />

                    <EditText android:id="@+id/et_price" />
                    <TextView android:text="EUR" />
                </androidx.constraintlayout.widget.ConstraintLayout>""",
                encoding="utf-8",
            )
            doc = parse(layout_xml)
            scan = scan_layout(doc)
            env = ReaderEnv(namespace="com.test", strings={}, styles={})
            fields = [build_field(n, fam, doc, env, par) for n, par, fam in scan.candidates]
            by_id = {f.key.resource_name: f for f in attach_labels(tuple(fields), doc, env)}

            # CONSTRAINT toma SOLO el primero en orden de preferencia (Start_toEndOf > Top_toBottomOf)
            et_c = by_id["com.test:id/et_constrained"]
            c_labels = [l for l in et_c.labels if l.kind == LabelKind.CONSTRAINT]
            self.assertEqual(len(c_labels), 1)
            self.assertEqual(c_labels[0].resource_name, "com.test:id/lbl_start")

            # Se registran el texto anterior y el posterior mas cercanos (en ese orden),
            # saltando el ImageView decorativo y aceptando elementos sin id
            et_name = by_id["com.test:id/et_name"]
            self.assertEqual(len(et_name.labels), 2)
            self.assertTrue(all(l.kind == LabelKind.ADJACENT for l in et_name.labels))
            self.assertIsNone(et_name.labels[0].resource_name)
            self.assertEqual(
                [l.text for l in et_name.labels], ["Nombre sin id", "Apellidos sin id"]
            )

            # et_price no tiene etiqueta anterior (choca con la barrera et_surname); solo "EUR" despues
            et_price = by_id["com.test:id/et_price"]
            self.assertEqual(len(et_price.labels), 1)
            self.assertEqual(et_price.labels[0].kind, LabelKind.ADJACENT)
            self.assertEqual(et_price.labels[0].text, "EUR")


if __name__ == "__main__":
    unittest.main()
