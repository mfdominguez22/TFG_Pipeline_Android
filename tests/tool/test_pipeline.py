import tempfile
import unittest
from pathlib import Path
from random import Random

from contentgen.context import EMPTY, Context, Source
from contentgen.model.project import from_dict, load_project_model, to_dict
from contentgen.pipeline import OptionalStage, Stage, execute
from contentgen.reader.stage import Reader


class TestContextAndPipeline(unittest.TestCase):
    def test_context_source_and_immutable_empty_map(self):
        ctx = Context(config={}, run=None, rng=Random(0), clock=None)
        self.assertIs(ctx.candidates, EMPTY)
        self.assertEqual([s.value for s in Source], ["pseudo", "llm", "llm_retrieval"])
        with self.assertRaises(TypeError):
            ctx.candidates[Source.PSEUDO] = ()  # type: ignore[index]
        self.assertIsNotNone(Stage)
        self.assertIsNotNone(OptionalStage)

    def test_reader_stage_pipeline_execute_and_json_persistence(self):
        fixture_root = Path("tests/fixtures/android/test_app")
        expected_path = fixture_root / "expected_project_model.json"
        expected_model = load_project_model(expected_path)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "run_001"
            ticks = iter([1000, 1025])
            ctx = Context(
                config={"project_root": fixture_root, "out_dir": out_dir},
                run=None,
                rng=Random(0),
                clock=lambda: next(ticks),
            )
            result_ctx = execute(ctx, [Reader()])

            self.assertIsNotNone(result_ctx.project)
            self.assertEqual(result_ctx.project, expected_model)
            self.assertEqual(len(result_ctx.trace), 1)
            self.assertEqual(result_ctx.trace[0].stage_name, "reader")
            self.assertTrue(result_ctx.trace[0].executed)
            self.assertEqual(result_ctx.trace[0].duration_ms, 25)

            saved_path = out_dir / "project_model.json"
            self.assertTrue(saved_path.exists())
            reloaded = load_project_model(saved_path)
            self.assertEqual(reloaded, expected_model)

            # Validar rechazo de schemaVersion desconocido
            bad_payload = to_dict(expected_model)
            bad_payload["schemaVersion"] = "9.9"
            with self.assertRaises(ValueError):
                from_dict(bad_payload)


if __name__ == "__main__":
    unittest.main()
