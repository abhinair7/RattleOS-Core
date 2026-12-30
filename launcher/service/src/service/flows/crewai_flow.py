"""CrewAI, to try out quickly whether two roles do better than one. Measure it against a single call on the same cases: a second role costs a second
answer and is one more place for a mistake."""

from __future__ import annotations

from typing import Any

from crewai import LLM, Agent, Crew, Process, Task
from crewai.tools import tool

from .. import rag


def build(papers: rag.Papers, address: str, name: str) -> Any:
    @tool("search_papers")
    def search(question: str) -> str:
        """Finds the passages of the company's papers that fit a question. Use it before every answer."""
        return "\n\n".join(f"{f.passage.paper}, page {f.passage.page}\n{f.passage.text}" for f in papers.find(question)) or rag.UNKNOWN

    model = LLM(model=name, base_url=address, temperature=0)
    reader = Agent(role="Reader", goal="Find what the papers say about: {question}", backstory="You quote, and add nothing.", tools=[search], llm=model, max_iter=4)
    checker = Agent(role="Checker", goal="Take out whatever the quotes don't say", backstory="You compare each sentence with its quote.", llm=model, max_iter=2)
    find = Task(description="Answer from the papers: {question}", expected_output="At most three sentences, each with paper and page", agent=reader)
    check = Task(description="Compare the answer with its quotes and correct it.", expected_output="The corrected answer with paper and page", agent=checker, context=[find], human_input=True)
    return Crew(agents=[reader, checker], tasks=[find, check], process=Process.sequential)


# build(papers, "http://127.0.0.1:11434", "ollama/granite4:3b").kickoff(inputs={"question": "..."})
