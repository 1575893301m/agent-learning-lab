import unittest
from pathlib import Path
import tempfile

import main


class PlanSolveTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_parses_ordered_subtasks(self):
        async def model(messages):
            return '[{"task_id":"T1","description":"列文件"},{"task_id":"T2","description":"读取并总结"}]'

        tasks = await main.planner_agent("总结文档", model=model)
        self.assertEqual([task.task_id for task in tasks], ["T1", "T2"])
        self.assertEqual(tasks[0].status, "pending")

    async def test_planner_accepts_tasks_object_response(self):
        async def model(messages):
            return '{"tasks":[{"task_id":"T1","description":"列文件"}]}'

        tasks = await main.planner_agent("总结文档", model=model)
        self.assertEqual([task.task_id for task in tasks], ["T1"])

    async def test_solver_calls_tool_then_finishes_with_observation(self):
        outputs = iter([
            '{"action":"tool_call","tool_name":"echo","args":{"value":"observed"}}',
            '{"action":"finish","result":"完成 observed"}',
        ])
        seen = []

        async def model(messages):
            if len(messages) > 2:
                seen.append(messages[-1]["content"])
            return next(outputs)

        async def echo(value):
            return value

        task = main.SubTask("T1", "调用 echo")
        context = {}
        await main.solver_agent(task, context, model=model, tools={"echo": echo})
        self.assertEqual(task.status, "success")
        self.assertEqual(task.result, "完成 observed")
        self.assertIn("Observation", seen[0])
        self.assertEqual(context["T1"], "完成 observed")

    async def test_pipeline_subtask_is_limited_to_its_tool_and_uses_observation(self):
        calls = []

        async def model(messages):
            raise AssertionError("标准文档子任务不应让模型决定工具调用")

        async def list_files(folder_path):
            calls.append(folder_path)
            return '["doc1.md"]'

        async def read_file(file_path):
            raise AssertionError("list_files 子任务不应调用 read_md")

        task = main.SubTask("list_files", "列出 Markdown 文件")
        context = {}
        await main.solver_agent(
            task,
            context,
            model=model,
            tools={"list_md_files": list_files, "read_md": read_file},
        )
        self.assertEqual(task.status, "success")
        self.assertEqual(calls, ["."])
        self.assertEqual(task.result, '["doc1.md"]')
        self.assertEqual(context["list_files"], ["doc1.md"])

    async def test_wrong_tool_is_reported_and_solver_retries_with_allowed_tool(self):
        observations = []

        async def model(messages):
            if "Planner" in messages[0]["content"]:
                return "[]"
            raise AssertionError("标准文档子任务不应让模型决定工具调用")

        async def summarize(text):
            observations.append(text)
            return "summary text"

        task = main.SubTask("generate_summaries", "生成摘要")
        await main.solver_agent(
            task,
            {"read_files": {"doc.md": "source text"}},
            model=model,
            tools={"generate_summary": summarize, "list_md_files": summarize},
        )
        self.assertEqual(task.status, "success")
        self.assertEqual(observations, ["source text"])
        self.assertEqual(main.parse_json(task.result), {"doc.md": "summary text"})

    async def test_end_to_end_document_pipeline_processes_all_files(self):
        with tempfile.TemporaryDirectory() as source_dir, tempfile.TemporaryDirectory() as output_dir:
            source = Path(source_dir)
            (source / "one.md").write_text("first document", encoding="utf-8")
            (source / "two.md").write_text("second document", encoding="utf-8")

            async def model(messages):
                system = messages[0]["content"]
                if "Planner" in system:
                    return '[{"task_id":"T1","description":"generic plan"}]'
                return "摘要：" + messages[-1]["content"]

            tools = main.make_tools(workspace=source, output_dir=Path(output_dir), model=model)
            state = await main.plan_and_solve(
                "处理 notes 文件夹下所有 Markdown 文件，读取内容、生成摘要、保存摘要，并统计总字符数",
                model=model,
                tools=tools,
            )

            self.assertEqual([task.status for task in state.sub_tasks], ["success"] * 5)
            self.assertEqual(state.global_context["list_files"], ["one.md", "two.md"])
            self.assertEqual(set(state.global_context["read_files"]), {"one.md", "two.md"})
            self.assertEqual(set(state.global_context["generate_summaries"]), {"one.md", "two.md"})
            self.assertEqual(state.global_context["count_total_chars"], len("firstdocumentseconddocument"))
            self.assertTrue((Path(output_dir) / "one_summary.md").is_file())
            self.assertTrue((Path(output_dir) / "two_summary.md").is_file())

    async def test_failed_task_can_be_retried_alone(self):
        outputs = iter([
            '{"action":"tool_call","tool_name":"missing","args":{}}',
            '{"action":"finish","result":"fixed"}',
        ])

        async def model(messages):
            return next(outputs)

        state = main.PlanSolveTaskState("task", sub_tasks=[main.SubTask("T1", "subtask", status="failed", error="old error")])
        result = await main.retry_failed_subtask(state, "T1", model=model, tools={})
        self.assertEqual(result.status, "success")
        self.assertEqual(result.attempts, 2)  # 首次执行失败，随后单独重试一次

    async def test_document_paths_stay_in_workspace(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermissionError):
                main.safe_path("../escape.md", Path(tmp))


if __name__ == "__main__":
    unittest.main()
