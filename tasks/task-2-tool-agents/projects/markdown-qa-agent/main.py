"""本地 Markdown 笔记问答 Agent：检索由 Python 完成，回答由模型完成。"""

from pathlib import Path  # 用于跨平台处理文件路径。
import re  # 用正则表达式切分段落、识别 Action。
from typing import TypedDict  # 给字典数据声明结构，便于理解和检查。

import ollama  # 调用本地 Ollama 模型。
from sklearn.feature_extraction.text import TfidfVectorizer  # 把文本转换为 TF-IDF 向量。
from sklearn.metrics.pairwise import cosine_similarity  # 计算问题和段落的相似度。

MODEL = "qwen2.5:3b"  # 本地 Ollama 使用的模型名称。
PROJECT_ROOT = Path(__file__).resolve().parent  # 当前项目目录。
NOTES_DIR = PROJECT_ROOT / "notes"  # 存放 Markdown 笔记的目录。
MAX_STEPS = 3  # 限制模型最多循环几轮，避免无限循环。


class Note(TypedDict):
    """一篇笔记在程序中的统一数据结构。"""
    filename: str
    content: str


class SearchResult(TypedDict):
    """一个被检索出来的段落，以及它的相似度分数。"""
    filename: str
    content: str
    score: float


def load_notes(folder_path: Path = NOTES_DIR) -> list[Note]:
    """Read Markdown notes recursively from the selected notes directory."""
    # 将输入路径转成绝对路径，避免从不同目录运行时找错文件。
    folder = Path(folder_path).resolve()  # 允许调用者传字符串或 Path，并转成绝对路径。
    if not folder.is_dir():
        return []

    notes: list[Note] = []  # 创建空列表，逐篇保存读取结果。
    # 递归查找所有 Markdown 文件，并按路径排序保证结果稳定。
    for path in sorted(folder.rglob("*.md")):
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8").strip()  # UTF-8 读取并删除首尾空白。
        if content:
            notes.append({
                "filename": path.relative_to(folder).as_posix(),
                "content": content,
            })
    return notes


def _split_into_chunks(notes: list[Note]) -> list[SearchResult]:
    # 将每篇笔记按空行切成段落，检索粒度从“整篇文件”变成“段落”。
    chunks: list[SearchResult] = []  # 保存所有可参与检索的段落。
    for note in notes:
        for paragraph in re.split(r"\n\s*\n", note["content"]):
            text = paragraph.strip()
            if text:
                chunks.append({"filename": note["filename"], "content": text, "score": 0.0})
    return chunks


def search_relevant_notes(
    question: str,
    notes: list[Note],
    top_k: int = 3,
    threshold: float = 0.08,
) -> list[SearchResult]:
    """Rank note paragraphs using character n-gram TF-IDF similarity."""
    if not question.strip() or top_k <= 0 or not notes:
        return []

    chunks = _split_into_chunks(notes)
    if not chunks:
        return []

    # 把所有候选段落和用户问题放进同一个语料集合中。
    corpus = [chunk["content"] for chunk in chunks] + [question.strip()]  # 最后一项固定是用户问题。
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(1, 3))
    matrix = vectorizer.fit_transform(corpus)
    # 最后一行是问题，计算它与每个笔记段落的余弦相似度。
    scores = cosine_similarity(matrix[-1], matrix[:-1]).ravel()

    ranked = sorted(  # 过滤低分段落后，再按相似度从高到低排序。
        (
            {**chunk, "score": float(scores[index])}
            for index, chunk in enumerate(chunks)
            if scores[index] >= threshold
        ),
        key=lambda result: result["score"],
        reverse=True,
    )
    return ranked[:top_k]


SYSTEM_PROMPT = """
你是本地 Markdown 笔记问答 Agent。
判断用户是否在询问本地笔记中的个人记录、项目内容或学习历史。
这类问题必须先检索，不要用模型自身知识猜测。需要检索时，只输出：Action: search_notes
与本地笔记无关的一般知识问题可以直接回答，并以 Final Answer: 开头。
收到 Observation 后，只能依据其中的笔记片段回答；如果片段没有答案，明确说明没有查到，不要编造。

示例：
用户：我第二个 Agent 项目是什么？
助手：Action: search_notes
用户：Observation: 文件 learn-log.md 记录“第二个项目是本地 Markdown 笔记问答 Agent”。
助手：Final Answer: 你的第二个 Agent 项目是本地 Markdown 笔记问答 Agent。
"""


def _format_observation(results: list[SearchResult]) -> str:
    # 将检索结果格式化为模型能读懂的 Observation 文本。
    if not results:
        return "没有找到与问题足够相关的笔记内容。"
    return "\n\n".join(
        f"文件：{result['filename']}（相似度 {result['score']:.3f}）\n{result['content']}"
        for result in results
    )


def react_agent(question: str, max_steps: int = MAX_STEPS) -> str:
    # 这是 Agent/Harness 主循环：模型决策，Python 执行检索，再把结果回填。
    notes = load_notes()  # Agent 开始时先把本地笔记加载到内存。
    observation_received = False
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]

    for step in range(max_steps):  # 最多执行 max_steps 轮，step 仅用于表达当前轮次。
        # 每一轮都把完整 messages 发送给模型，让模型看到历史上下文。
        response = ollama.chat(model=MODEL, messages=messages, stream=False)  # 请求模型决策。
        content = response["message"]["content"].strip()
        print(f"\n--- Agent step ---\n{content}")

        # 从模型文本中识别它是否请求调用 search_notes 工具。
        match = re.search(r"Action:\s*search_notes\b", content, re.IGNORECASE)
        if match and observation_received:
            observation = "笔记检索结果已经提供，请勿重复检索；请直接基于已有 Observation 回答原问题。"
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": f"Observation: {observation}"})
            continue

        if match:
            # Python 真正执行检索，模型本身不会直接读取文件。
            results = search_relevant_notes(question, notes)
            observation = _format_observation(results)
            messages.append({"role": "assistant", "content": content})
            messages.append({
                "role": "user",
                "content": f"Observation:\n{observation}\n请基于以上笔记回答原问题。",
            })
            observation_received = True
            continue

        if "Final Answer:" in content:
            # 找到最终答案标记后，提取标记后面的正文返回给用户。
            return content.split("Final Answer:", 1)[1].strip()
        if observation_received and content:
            return content
        else:
            observation = "输出格式错误。需要查询笔记时只输出 Action: search_notes；最终回答请以 Final Answer: 开头。"
            messages.append({"role": "assistant", "content": content})
            messages.append({"role": "user", "content": f"Observation: {observation}"})

    return "超过最大步骤限制"


if __name__ == "__main__":
    question = input("请输入关于本地 Markdown 笔记的问题：")
    print("\n==== 最终回答 ====\n" + react_agent(question))
