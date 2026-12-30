"""LangChain, for its many connectors and for an answer in a fixed form. The search stays ours, so its numbers stay comparable."""

from __future__ import annotations

from typing import Any

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableLambda
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from .. import rag


class Said(BaseModel):
    answer: str = Field(description="At most three sentences, from the passages only")
    sources: list[int] = Field(description="Numbers of the passages that were used")


def build(papers: rag.Papers, address: str, name: str, key: str = "none") -> Any:
    model = ChatOpenAI(base_url=address, model=name, api_key=key, temperature=0, timeout=60, max_retries=2)
    prompt = ChatPromptTemplate.from_messages([("system", rag.RULES), ("human", "{passages}\n\nQuestion: {question}")])

    def look(question: str) -> dict[str, str]:
        found = papers.find(question)
        return {"question": question, "passages": "\n\n".join(f"[{n}] {f.passage.paper}\n{f.passage.text}" for n, f in enumerate(found, 1))}

    return RunnableLambda(look) | prompt | model.with_structured_output(Said)
