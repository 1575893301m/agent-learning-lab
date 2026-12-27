import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class ToolTests(unittest.TestCase):
    def test_list_dir_and_read_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "notes.md").write_text("Agent memory", encoding="utf-8")
            (root / "ignore.py").write_text("pass", encoding="utf-8")
            self.assertIn("notes.md", main.list_dir(str(root)))
            self.assertNotIn("ignore.py", main.list_dir(str(root)))
            self.assertIn("Agent memory", main.read_file(str(root / "notes.md")))

    def test_tools_return_errors_as_observations(self):
        self.assertIn("路径不存在", main.list_dir("missing-folder"))
        self.assertIn("文件不存在", main.read_file("missing-file.md"))


class ParsingTests(unittest.TestCase):
    def test_parse_plain_and_fenced_json(self):
        raw = '{"thought":"read","action":{"name":"read_file","args":{"file_path":"a.md"}}}'
        self.assertEqual(main.parse_llm_output(raw)["action"]["name"], "read_file")
        fenced = "```json\n" + raw + "\n```"
        self.assertIsNotNone(main.parse_llm_output(fenced))
        wrapped = "好的，执行如下：\n" + raw + "\n以上。"
        self.assertIsNotNone(main.parse_llm_output(wrapped))

    def test_parse_rejects_invalid_shape(self):
        self.assertIsNone(main.parse_llm_output("not json"))
        self.assertIsNone(main.parse_llm_output('{"action": {}}'))


class AgentTests(unittest.TestCase):
    @patch("main.call_ollama")
    def test_memory_keeps_observation_for_next_question(self, call):
        call.side_effect = [
            json.dumps({"thought": "list", "action": {"name": "list_dir", "args": {"folder_path": "."}}}),
            json.dumps({"thought": "done", "action": {"name": "finish", "args": {"result": "已列出目录"}}}),
            json.dumps({"thought": "use memory", "action": {"name": "finish", "args": {"result": "根据之前的目录回答"}}}),
        ]
        agent = main.DocumentAgent(max_steps=3)
        self.assertEqual(agent.run("列出文件"), "已列出目录")
        self.assertEqual(agent.run("读取其中第一个文件"), "根据之前的目录回答")
        self.assertTrue(any("目录" in turn["observation"] for turn in agent.memory))

    @patch("main.call_ollama")
    def test_invalid_json_is_retried(self, call):
        call.side_effect = [
            "这不是 JSON",
            json.dumps({"thought": "done", "action": {"name": "finish", "args": {"result": "完成"}}}),
        ]
        agent = main.DocumentAgent(max_steps=1, max_retry=2)
        self.assertEqual(agent.run("完成"), "完成")
        self.assertEqual(call.call_count, 2)
        self.assertIn("上一次输出无法解析", call.call_args_list[1].args[0])

    @patch("main.call_ollama")
    def test_tool_error_is_returned_to_next_prompt(self, call):
        call.side_effect = [
            json.dumps({"thought": "read missing", "action": {"name": "read_file", "args": {"file_path": "missing.md"}}}),
            json.dumps({"thought": "finish", "action": {"name": "finish", "args": {"result": "已知文件不存在"}}}),
        ]
        agent = main.DocumentAgent(max_steps=2)
        self.assertEqual(agent.run("读取文件"), "已知文件不存在")
        prompt = call.call_args_list[1].args[0]
        self.assertIn("文件不存在", prompt)

    @patch("main.call_ollama")
    def test_repeated_action_is_not_executed_again(self, call):
        action = json.dumps({
            "thought": "list again",
            "action": {"name": "list_dir", "args": {"folder_path": "."}},
        })
        call.side_effect = [
            action,
            action,
            json.dumps({"thought": "done", "action": {"name": "finish", "args": {"result": "完成"}}}),
        ]
        agent = main.DocumentAgent(max_steps=3)
        self.assertEqual(agent.run("列出文件"), "完成")
        self.assertIn("已经执行过", agent.memory[1]["observation"])

    @patch("main.call_ollama")
    def test_repeated_action_has_a_safe_fallback(self, call):
        action = json.dumps({
            "thought": "read",
            "action": {"name": "read_file", "args": {"file_path": "missing.md"}},
        })
        call.side_effect = [action, action, action]
        agent = main.DocumentAgent(max_steps=8)
        result = agent.run("读取文件")
        self.assertIn("文件摘要", result)
        self.assertIn("文件不存在", result)


if __name__ == "__main__":
    unittest.main()
