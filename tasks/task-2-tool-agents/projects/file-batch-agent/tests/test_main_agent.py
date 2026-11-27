import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main_agent


class ModelPlannedAgentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "workspace"
        self.output = Path(self.temp.name) / "output"
        self.root.mkdir()
        self.output.mkdir()
        (self.root / "notes.md").write_text("Agent uses tools.\n\nOther text.", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    @patch("main_agent.ollama.chat")
    def test_model_plans_multiple_actions_and_finishes_after_write(self, chat):
        responses = [
            '{"action":"list_files"}',
            '{"action":"read_file","filename":"notes.md"}',
            '{"action":"filter_paragraphs","filename":"notes.md","keyword":"Agent"}',
            '{"action":"write_summary","output_name":"summary.md","content":"# Summary\\n\\nAgent uses tools."}',
            '{"action":"finish","answer":"总结已保存。"}',
        ]
        chat.side_effect = [
            {"message": {"content": content}} for content in responses
        ]
        result = main_agent.run_agent("筛选 Agent 并保存为 summary.md", work_dir=self.root, output_dir=self.output)
        self.assertEqual(result, "总结已保存。")
        self.assertEqual(chat.call_count, 5)
        self.assertTrue((self.output / "summary.md").is_file())
        self.assertIn("Observation:", chat.call_args_list[1].kwargs["messages"][-1]["content"])

    @patch("main_agent.ollama.chat")
    def test_finish_is_rejected_before_summary_is_written(self, chat):
        chat.side_effect = [
            {"message": {"content": '{"action":"finish","answer":"已完成"}'}},
            {"message": {"content": '{"action":"finish","answer":"已完成"}'}},
        ]
        result = main_agent.run_agent("任务", max_steps=2, work_dir=self.root, output_dir=self.output)
        self.assertEqual(result, "超过最大步骤限制，任务未确认完成。")
        self.assertIn("尚未完成", chat.call_args_list[1].kwargs["messages"][-1]["content"])

    @patch("main_agent.ollama.chat")
    def test_invalid_model_action_is_returned_as_observation(self, chat):
        chat.side_effect = [
            {"message": {"content": "I will read the file"}},
            {"message": {"content": '{"action":"list_files"}'}},
        ]
        result = main_agent.run_agent("任务", max_steps=2, work_dir=self.root, output_dir=self.output)
        self.assertEqual(result, "超过最大步骤限制，任务未确认完成。")
        second_prompt = "\n".join(
            message["content"] for message in chat.call_args_list[1].kwargs["messages"]
        )
        self.assertIn("不是有效 JSON", second_prompt)

    def test_parser_rejects_multiple_json_objects(self):
        with self.assertRaises(ValueError):
            main_agent._parse_action('{"action":"list_files"}{"action":"finish","answer":"x"}')


if __name__ == "__main__":
    unittest.main()
