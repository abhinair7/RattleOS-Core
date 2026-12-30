"""LlamaIndex, when most of the work is reading papers. Our passages go in as they are, so its answers can be held against ours."""

from __future__ import annotations

from typing import Any, Sequence

from llama_index.core import VectorStoreIndex
from llama_index.core.schema import TextNode
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.llms.openai_like import OpenAILike

from ..shapes import Passage


def build(passages: Sequence[Passage], address: str, name: str, embedder: str, key: str = "none") -> Any:
    nodes = [TextNode(id_=str(p.id), text=p.text, metadata={"paper": p.paper, "page": p.page}) for p in passages]
    index = VectorStoreIndex(nodes, embed_model=HuggingFaceEmbedding(model_name=embedder))
    return index.as_query_engine(llm=OpenAILike(model=name, api_base=address, api_key=key, is_chat_model=True, temperature=0), similarity_top_k=4)


# answer = build(...).query("How long do we keep inspection records?")
# print(answer, [(n.metadata["paper"], n.metadata["page"], n.score) for n in answer.source_nodes])
