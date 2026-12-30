import pytest


def test_a_table_is_judged_on_rows_it_never_saw():
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    import numpy as np

    from service.training.table import score

    draw = np.random.default_rng(0)
    x = draw.normal(size=600)
    rows = pd.DataFrame({"x": x, "word": draw.choice(["a", "b"], 600), "who": [f"c{i % 30}" for i in range(600)], "late": (x + draw.normal(size=600) > 0.8).astype(int)})
    assert score(rows, "late", "who").worth
    by_name = pd.DataFrame({"name": rows["who"], "who": rows["who"], "late": [int(draw.integers(2)) for _ in range(30)] * 20})
    assert score(by_name, "late").model > 0.95 > score(by_name, "late", "who").model  # Known by name, it looks perfect and has learned nothing.
