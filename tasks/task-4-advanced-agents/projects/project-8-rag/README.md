# 项目 8：手写简易向量检索 Agent（RAG）

## 学习目标

- 清洗文档并用滑动窗口分块。
- 调用 Ollama embedding 模型把文本片段和问题转成向量。
- 使用 NumPy 手写向量存储、余弦相似度和 Top-K 检索；不使用 RAG/向量数据库框架。
- 把检索片段交给聊天模型，要求答案基于证据并展示来源。

## 运行

```powershell
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
python main.py
```

将 `.txt` / `.md` 放入 `knowledge_base/`。默认启动时若目录为空，会创建一份演示笔记。索引目前保存在内存中，退出程序后需重新建立。

可通过 `OLLAMA_BASE_URL`、`OLLAMA_MODEL`、`OLLAMA_EMBED_MODEL`、`RAG_KB_DIR` 配置服务和目录。兼容新版 `/api/embed` 与旧版 `/api/embeddings`。

## 测试

```powershell
python -m unittest discover -s tests -v
```

测试覆盖切块、维度校验、余弦排序和检索增强问答，不需要 Ollama。
