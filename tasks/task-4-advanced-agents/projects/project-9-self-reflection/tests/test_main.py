import unittest
import tempfile
from pathlib import Path

import main


class ReflectionTests(unittest.IsolatedAsyncioTestCase):
    def test_deterministic_analysis_and_verification(self):
        rows = [{"sales": "10", "price": "2"}, {"sales": "20", "price": "3"}]
        result = main.analyze_csv(rows, [
            {"operation": "sum", "column": "sales"},
            {"operation": "avg", "column": "sales"},
            {"operation": "count_rows"},
        ])
        result["rows"] = rows
        result["requested"] = [
            {"operation": "sum", "column": "sales"},
            {"operation": "avg", "column": "sales"},
            {"operation": "count_rows"},
        ]
        self.assertEqual(main.verify_metrics(result), [])
        result["metrics"][0]["value"] = -99
        self.assertTrue(main.verify_metrics(result))

    async def test_reflection_detects_omission_and_repair_adds_metric(self):
        plans = iter([
            '{"file_path":"sales.csv","requested":[{"operation":"sum","column":"sales"},{"operation":"count_rows"}]}',
            '{"file_path":"sales.csv","requested":[{"operation":"sum","column":"sales"},{"operation":"count_rows"},{"operation":"sum","column":"price"}]}',
        ])
        reviews = iter([
            '{"reflection":"遗漏了单价总和","need_fix":true,"missing":[{"operation":"sum","column":"price"}]}',
            '{"reflection":"全部指标齐全且核验通过","need_fix":false,"missing":[]}',
        ])

        async def model(messages):
            if "评审 Agent" in messages[0]["content"]:
                return next(reviews)
            return next(plans)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sales.csv").write_text("sales,price\n10,2\n20,3\n", encoding="utf-8")
            state = await main.self_reflection_main(
                "sales.csv 统计销量总和、单价总和和行数", model=model, workspace=root, max_reflect_rounds=3
            )
        self.assertEqual(state.reflect_round, 2)
        self.assertEqual(state.execution_result["metrics"][-1]["value"], 5.0)
        self.assertEqual(len(state.history), 2)

    async def test_workspace_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermissionError):
                main.safe_csv_path("../secret.csv", Path(tmp))


if __name__ == "__main__":
    unittest.main()
