import pytest


def test_nobody_learns_from_the_future(tmp_path):
    pd = pytest.importorskip("pandas")
    from service.pipelines.features import Features

    store = Features(tmp_path)
    store.put("credit", pd.DataFrame({"customer": ["Tern", "Tern", "Lumen"], "known": ["2027-01-01", "2027-02-01", "2027-01-15"], "late": [1, 9, 2]}), "customer")
    asked = pd.DataFrame({"customer": ["Tern", "Lumen", "Tern", "Tern"], "at": ["2027-02-02", "2027-01-10", "2027-01-20", "2027-02-01"]})
    got = store.at("credit", asked, "customer", ["late"])
    assert got["customer"].tolist() == asked["customer"].tolist() and got["late"].fillna(-1).tolist() == [9, -1, 1, 1]
    with pytest.raises(ValueError, match="past"):
        store.put("credit", pd.DataFrame({"customer": ["Tern"], "known": ["2027-01-01"], "late": [5]}), "customer")
