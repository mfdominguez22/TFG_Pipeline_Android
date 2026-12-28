import ast
import tempfile
import unittest
from pathlib import Path

from contentgen.model.project import FieldKey, OverwriteLevel, Reason
from contentgen.reader.code_analysis import CodeEvidence, NoCodeAnalysis
from contentgen.reader.overwrite import mark_overwrite
from contentgen.reader.project import locate
from contentgen.reader.stage import run_reader_stage


class TestDependencyRules(unittest.TestCase):
    def _reader_imports(self, module_path: Path) -> set[str]:
        tree = ast.parse(module_path.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith("contentgen.reader"):
                    imported.add(node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("contentgen.reader"):
                        imported.add(alias.name)
        return imported

    def test_reader_internal_dependency_rules(self):
        reader_dir = Path("src/contentgen/reader")
        # classes.py y code_analysis.py no importan de ningun otro modulo del Lector
        self.assertEqual(self._reader_imports(reader_dir / "classes.py"), set())
        self.assertEqual(self._reader_imports(reader_dir / "code_analysis.py"), set())
        # strings, styles, layouts y labels solo dependen de xmlio, classes y model
        self.assertEqual(self._reader_imports(reader_dir / "strings.py"), set())
        self.assertEqual(self._reader_imports(reader_dir / "styles.py"), set())
        self.assertTrue(
            self._reader_imports(reader_dir / "layouts.py") <= {"contentgen.reader.classes"}
        )
        self.assertTrue(
            self._reader_imports(reader_dir / "labels.py") <= {"contentgen.reader.classes"}
        )


class TestProjectOverwriteAndStage(unittest.TestCase):
    def test_locate_discovers_non_app_module_and_rejects_multiple_app_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Modulo unico llamado 'mobile' + libreria 'corelib'
            mobile = root / "mobile"
            (mobile / "src" / "main" / "res" / "layout").mkdir(parents=True)
            (mobile / "src" / "main" / "kotlin").mkdir(parents=True)
            (mobile / "build.gradle.kts").write_text(
                """plugins { id("com.android.application") }
                android {
                    // namespace = "com.wrong.comment"
                    testNamespace = "com.wrong.test"
                    namespace = "com.correct.mobile"
                }""",
                encoding="utf-8",
            )
            lib = root / "corelib"
            lib.mkdir(parents=True)
            (lib / "build.gradle.kts").write_text(
                """plugins { id("com.android.library") }
                android { namespace = "com.correct.lib" }""",
                encoding="utf-8",
            )

            info = locate(root)
            self.assertEqual(info.module, "mobile")
            self.assertEqual(info.namespace, "com.correct.mobile")
            self.assertEqual(len(info.source_dirs), 1)
            self.assertEqual(info.source_dirs[0].name, "kotlin")

            # Anadir segundo modulo de aplicacion 'wear' -> debe detenerse enumerandolos
            wear = root / "wear"
            wear.mkdir(parents=True)
            (wear / "build.gradle.kts").write_text(
                """plugins { id("com.android.application") }
                android { namespace = "com.correct.wear" }""",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError) as ctx_err:
                locate(root)
            self.assertIn("mobile", str(ctx_err.exception))
            self.assertIn("wear", str(ctx_err.exception))

            # Indicando el modulo explicitamente si funciona
            info_wear = locate(root, module="wear")
            self.assertEqual(info_wear.namespace, "com.correct.wear")

    def test_overwrite_not_detected_when_analyzed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "app"
            (app / "src" / "main" / "res" / "layout").mkdir(parents=True)
            (app / "src" / "main" / "res" / "values").mkdir(parents=True)
            (app / "build.gradle").write_text("android { namespace 'com.demo' }", encoding="utf-8")
            (app / "src" / "main" / "res" / "layout" / "main.xml").write_text(
                '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android">'
                '<TextView android:id="@+id/tv1" android:text="Fijo" />'
                '<TextView android:id="@+id/tv2" android:text="Dinamico" />'
                "</LinearLayout>",
                encoding="utf-8",
            )

            model = run_reader_stage(project_root=root)
            self.assertEqual(model.layouts[0].path, "app/src/main/res/layout/main.xml")
            self.assertEqual(model.fields[0].key.layout_path, "app/src/main/res/layout/main.xml")
            self.assertEqual(model.fields[0].overwrite.level, OverwriteLevel.NOT_ANALYZED)

            evidence = CodeEvidence(
                assignments={"com.demo:id/tv2": True},
                analyzed=True,
            )
            updated = mark_overwrite(model.fields, evidence)
            self.assertEqual(updated[0].overwrite.level, OverwriteLevel.NOT_DETECTED)
            self.assertEqual(updated[1].overwrite.level, OverwriteLevel.PROBABLE)
            self.assertIn(Reason.CODE_ASSIGNMENT, updated[1].overwrite.reasons)

            no_ev = NoCodeAnalysis().analyze(locate(root), model.fields)
            self.assertFalse(no_ev.analyzed)

    def test_summarize_unresolved_count_and_postcondition_error_messages(self):
        fixture_root = Path("tests/fixtures/android/test_app")
        model = run_reader_stage(project_root=fixture_root)
        summary = model.summarize()
        self.assertEqual(summary.total_fields, 2)
        self.assertEqual(summary.fields_with_unresolved_attrs, 1)
        self.assertEqual(model.counts.attributes_resolved_from_styles, 1)

        with self.assertRaises(ValueError):
            run_reader_stage(project_root=fixture_root, code_analysis_config="inexistente")

        # Postcondicion sin campos debe informar de layouts y elementos de texto
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / "app"
            (app / "src" / "main" / "res" / "layout").mkdir(parents=True)
            (app / "build.gradle").write_text("android { namespace 'com.empty' }", encoding="utf-8")
            (app / "src" / "main" / "res" / "layout" / "only_noid.xml").write_text(
                '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android">'
                '<TextView android:text="Sin id" />'
                "</LinearLayout>",
                encoding="utf-8",
            )
            with self.assertRaises(RuntimeError) as err:
                run_reader_stage(project_root=root)
            msg = str(err.exception)
            self.assertIn("layouts_analizados=1", msg)
            self.assertIn("elementos_de_texto=1", msg)
            self.assertIn("sin_id=1", msg)


class TestSummaryAndIndex(unittest.TestCase):
    def test_summarize_covers_all_9_1_counts_and_fields_by_key_index(self):
        model = run_reader_stage(project_root=Path("tests/fixtures/android/test_app"))
        s = model.summarize()
        self.assertEqual(s.text_elements, model.counts.text_elements)
        self.assertEqual(s.text_elements_without_id, model.counts.text_elements_without_id)
        self.assertEqual(s.unknown_class_fields, 0)
        self.assertEqual(s.code_analysis, "none")
        self.assertEqual(s.attributes_resolved_from_styles, 1)
        self.assertEqual(s.malformed_files, ())
        self.assertEqual(sum(s.fields_by_origin.values()), s.total_fields)
        self.assertEqual(sum(s.fields_by_overwrite.values()), s.total_fields)
        first = model.fields[0]
        self.assertEqual(model.fields_by_key(first.key), (first,))
        self.assertEqual(model.fields_by_key(FieldKey("x", "y")), ())


if __name__ == "__main__":
    unittest.main()
