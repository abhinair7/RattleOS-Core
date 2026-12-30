"""The same night with Metaflow: python nightly_metaflow.py run. It keeps what each step made, so a failed night goes on where it stopped: resume."""

from metaflow import FlowSpec, Parameter, retry, step


class NightlyPapers(FlowSpec):
    company = Parameter("company", default="company")

    @retry(times=2)
    @step
    def start(self):
        from pathlib import Path

        from service import chunks

        self.passages = [p.model_dump() for p in chunks.cut(chunks.load(Path(self.company) / "papers.jsonl"))]
        self.next(self.check)

    @step
    def check(self):
        from pathlib import Path

        from service import evaluate, rag
        from service.shapes import Case, Passage

        papers = rag.Papers(Passage(**p) for p in self.passages)
        cases = [Case.model_validate_json(line) for line in (Path(self.company) / "cases.jsonl").read_text(encoding="utf-8").splitlines()]
        marks = [evaluate.mark(papers, None, c) for c in cases if c.kind == "papers"]
        self.right = sum(m.right for m in marks)
        if self.right < 0.9 * len(marks):
            raise ValueError(f"Only {self.right} of {len(marks)} are found. Yesterday's search stays in place.")
        self.next(self.end)

    @step
    def end(self):
        print(f"{len(self.passages)} passages, {self.right} questions right")


if __name__ == "__main__":
    NightlyPapers()
