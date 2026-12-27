import asyncio
import tempfile
import unittest
from pathlib import Path

import main


class ParallelToolsTests(unittest.IsolatedAsyncioTestCase):
    async def test_parallel_safe_tools_and_confirmation_for_each_dangerous_tool(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("hello Agent", encoding="utf-8")
            confirmations = []
            calls = [
                {"name": "read_file", "args": {"file_path": "a.txt"}},
                {"name": "count_words", "args": {"text": "hello Agent"}},
                {"name": "delete_file", "args": {"file_path": "a.txt"}},
            ]
            original_read = main.TOOL_REGISTRY["read_file"]["func"]

            async def read(file_path):
                return await main.read_file(file_path, workspace=root)

            main.TOOL_REGISTRY["read_file"]["func"] = read
            try:
                result = await main.execute_safe_batch(calls[:2])
            finally:
                main.TOOL_REGISTRY["read_file"]["func"] = original_read
            self.assertEqual([item["result"] for item in result], ["hello Agent", "10"])

            async def delete(file_path):
                return await main.delete_file(file_path, workspace=root)

            original = main.TOOL_REGISTRY["delete_file"]["func"]
            main.TOOL_REGISTRY["delete_file"]["func"] = delete
            try:
                denied = await main.execute_dangerous(calls[2], lambda text: confirmations.append(text) or False)
                self.assertIn("拒绝", denied["error"])
                self.assertTrue((root / "a.txt").exists())
                approved = await main.execute_dangerous(calls[2], lambda _: True)
                self.assertIsNone(approved["error"])
                self.assertFalse((root / "a.txt").exists())
            finally:
                main.TOOL_REGISTRY["delete_file"]["func"] = original

    async def test_workspace_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermissionError):
                main.checked_path("../escape.txt", Path(tmp))

    async def test_agent_accepts_final_answer_after_tool_observation(self):
        outputs = iter([
            '{"tools":[{"name":"read_file","args":{"file_path":"a.txt"}}]}',
            '{"final":"已读取文件。"}',
        ])

        async def fake_model(messages):
            return next(outputs)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.txt").write_text("contents", encoding="utf-8")
            original = main.TOOL_REGISTRY["read_file"]["func"]

            async def read(file_path):
                return await main.read_file(file_path, workspace=root)

            main.TOOL_REGISTRY["read_file"]["func"] = read
            try:
                state = main.TaskState("读 a.txt")
                answer = await main.agent_loop(state, model=fake_model, confirm=lambda _: False)
            finally:
                main.TOOL_REGISTRY["read_file"]["func"] = original
        self.assertEqual(answer, "已读取文件。")
        self.assertIn("contents", state.messages[-1]["content"])


if __name__ == "__main__":
    unittest.main()
