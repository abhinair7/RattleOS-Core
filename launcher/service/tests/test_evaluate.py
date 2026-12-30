from service import chunks, evaluate, rag, synthetic
from service.shapes import Case, Mark, Page

PAPERS = rag.Papers(chunks.cut([Page(paper="Quality.txt", page=1, text="Keep inspection records for 15 years.")]))


def test_a_number_counts_as_a_whole_only():
    assert evaluate.same("There are 1,200 of them.", "1200") and evaluate.same("It is 12.", "12")
    assert not evaluate.same("There are 1,200 of them.", "12") and not evaluate.same("12.5 days", "12")
    assert evaluate.same("Ask Lumen Optics, please", "lumen optics") and not evaluate.same("Lumen Opticsal", "Lumen Optics")


def test_a_fault_has_a_name():
    case = Case(question="How long do we keep inspection records?", answer="15 years")
    assert evaluate.mark(PAPERS, lambda s, t: "For 15 years [1].", case).right
    assert evaluate.mark(PAPERS, lambda s, t: "Look into the records [1].", case).fault == "found and ignored"
    assert evaluate.mark(PAPERS, lambda s, t: "For 10 years [1].", case).fault == "held back"
    assert evaluate.mark(PAPERS, lambda s, t: rag.UNKNOWN, case).fault == "refused"
    lost = Case(question="How long do we keep inspection records?", answer="the blue binder")
    assert evaluate.mark(PAPERS, lambda s, t: "For 15 years [1].", lost).fault == "not found"
    marks = [Mark(case=case, said="", right=False, fault=f) for f in ("refused", "not found", "not found")]
    assert evaluate.heaps(marks) == [("not found", 2), ("refused", 1)]


def test_a_judge_that_favors_a_place_says_nothing():
    assert evaluate.judged(lambda s, t: "A", "q", "r", "one", "two") == 0
    better = lambda s, t: "A" if "A: good" in t else "B"  # noqa: E731
    assert evaluate.judged(better, "q", "r", "good", "bad") == 1 and evaluate.judged(better, "q", "r", "bad", "good") == 2


def test_agreement_takes_luck_out():
    assert evaluate.agreement([1, 2, 1, 2], [1, 2, 1, 2]) == 1
    assert evaluate.agreement([1, 1, 2, 2], [1, 2, 1, 2]) == 0


def test_a_small_gap_can_be_luck():
    assert evaluate.chance([False] * 3 + [True] * 7, [True] * 10) == 0.25
    assert evaluate.chance([False] * 8, [True] * 8) < 0.05


def test_a_made_question_has_its_answer_in_the_passage():
    passages = list(PAPERS.passages.values())
    assert synthetic.made(lambda s, t: '{"question": "When may old files go?", "answer": "15 years"}', passages)[0].answer == "15 years"
    for said in ('{"question": "When?", "answer": "20 years"}', "no idea", '{"question": "x"}', '{"question": "Is it 15 years?", "answer": "15 years"}'):
        assert synthetic.made(lambda s, t: said, passages) == []


def test_no_paper_stands_on_both_sides():
    cases = [Case(question=f"q{i}", answer="a", source=f"paper {i % 5}, page {i}") for i in range(40)]
    train, test = synthetic.split(cases)
    name = lambda c: c.source.split(", page")[0]  # noqa: E731
    assert test and len(train) + len(test) == 40 and not {name(c) for c in train} & {name(c) for c in test}


def test_it_is_right_to_say_nothing_where_nothing_stands():
    case = Case(question="How long do we keep holiday photos?")
    assert evaluate.mark(PAPERS, lambda s, t: rag.UNKNOWN, case).right
    assert evaluate.mark(PAPERS, lambda s, t: "Keep inspection records for 15 years [1].", case).fault == "made up"
