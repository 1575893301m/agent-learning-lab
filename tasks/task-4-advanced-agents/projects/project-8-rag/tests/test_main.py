import tempfile
import unittest
from pathlib import Path

import numpy as np

import main


class RAGTests(unittest.IsolatedAsyncioTestCase):
    def test_split_text_overlap_and_validation(self):
        chunks = main.split_text("abcdefghij", chunk_size=4, overlap=1)
        self.assertEqual(chunks, ["abcd", "defg", "ghij"])
        with self.assertRaises(ValueError):
            main.split_text("text", 4, 4)

    def test_vector_store_cosine_top_k(self):
        store = main.SimpleVectorStore()
        store.add(main.Chunk("a.md", 0, "same direction"), np.array([1, 0]))
        store.add(main.Chunk("b.md", 0, "opposite direction"), np.array([-1, 0]))
        self.assertAlmostEqual(store.cosine_similarity(np.array([1, 0]), np.array([1, 0])), 1.0)
        results = store.search(np.array([1, 0]), 1)
        self.assertEqual(results[0][1].source, "a.md")

    async def test_rag_retrieval_and_answer_uses_evidence(self):
        class FakeClient:
            async def embedding(self, text):
                return np.array([1, 0] if "ReAct" in text or "ReAct" in question else [0, 1], dtype=np.float32)

            async def chat(self, system, user):
                self.assert_context = "ReAct" in user
                return "ReAct 使用思考、行动和观察循环。"

        question = "ReAct 是什么？"
        agent = main.RAGAgent(client=FakeClient(), top_k=1)
        agent.vector_store.add(main.Chunk("notes.md", 0, "ReAct 使用思考、行动和观察循环。"), np.array([1, 0]))
        agent.vector_store.add(main.Chunk("other.md", 0, "RAG 先检索再生成。"), np.array([0, 1]))
        answer, matches = await agent.ask(question)
        self.assertIn("ReAct", answer)
        self.assertEqual(matches[0][1].source, "notes.md")

    async def test_index_blocks_path_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "kb"
            base.mkdir()
            outside = Path(tmp) / "outside.txt"
            outside.write_text("secret", encoding="utf-8")

            class FakeClient:
                async def embedding(self, text):
                    return np.array([1, 0])

            agent = main.RAGAgent(client=FakeClient())
            with self.assertRaises(PermissionError):
                await agent.add_document(outside, base_dir=base)


if __name__ == "__main__":
    unittest.main()
