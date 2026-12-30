import numpy as np
import pytest

from service import chunks, rag, stores
from service.embed import Words
from service.shapes import Page

PAGES = [
    Page(paper="Quality.txt", page=1, text="Every star tracker is tested for 72 hours before it ships.\n\nKeep inspection records for 15 years."),
    Page(paper="Travel.txt", page=1, text="Meals are paid up to 65 dollars a day.\n\nHand in receipts within 30 days of the trip."),
]


def test_no_word_is_lost_and_no_passage_is_too_long():
    text = "One two three. Four five six seven.\n\n" + "word " * 50 + "\n\nLast one."
    for most in (3, 7, 40, 500):
        got = chunks.cut([Page(paper="a", page=1, text=text)], most)
        assert " ".join(p.text for p in got).split() == text.split()
        assert max(len(p.text.split()) for p in got) <= most


def test_the_right_page_comes_first():
    found = rag.Papers(chunks.cut(PAGES)).find("How long do we keep inspection records?")
    assert found[0].passage.paper == "Quality.txt"


@pytest.mark.parametrize("name", ["Faiss", "Chroma"])
def test_every_store_finds_what_the_exact_one_finds(name, tmp_path):
    pytest.importorskip({"Faiss": "faiss", "Chroma": "chromadb"}[name])
    rows = Words(64)([f"word{i} word{i % 7} word{i % 3}" for i in range(200)])
    ids, texts = list(range(200)), [""] * 200
    exact, other = stores.Exact(), stores.Faiss(64) if name == "Faiss" else stores.Chroma(str(tmp_path))
    exact.add(ids, rows, texts)
    other.add(ids, rows, texts)
    want, got = exact.search(rows[5], "", 5), other.search(rows[5], "", 5)
    assert np.allclose([s for _, s in want], [s for _, s in got], atol=1e-4)


def test_an_answer_names_a_passage_that_was_shown():
    papers = rag.Papers(chunks.cut(PAGES))
    good = rag.ask(papers, lambda system, text: "For 15 years [1].", "How long do we keep inspection records?")
    assert good.known and good.sources[0].passage.paper == "Quality.txt"
    for said in ("For 15 years.", "For 15 years [9].", "", rag.UNKNOWN):
        assert not rag.ask(papers, lambda system, text: said, "How long do we keep inspection records?").known


def test_nothing_found_asks_no_model():
    def model(system, text):
        raise AssertionError("It was asked.")

    assert rag.ask(rag.Papers([]), model, "What about this?").text == rag.UNKNOWN
