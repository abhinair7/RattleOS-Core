import pytest


def test_odd_rows_are_kept_with_a_reason():
    pd = pytest.importorskip("pandas")
    from service.pipelines.clean_pandas import clean

    raw = pd.DataFrame({"order": [1, 1, 2, 3, 4, None], "customer": [" Lumen  Optics", " Lumen  Optics", "Tern", "", "Tern", "Tern"], "day": ["2027-01-04", "2027-01-04", "01/05/2027", "2027-01-06", "soon", "2027-01-08"], "amount": ["$1,200.50", "$1,200.50", "30", "5", "7", "9"]})
    good, odd = clean(raw)
    assert good["amount"].tolist() == [1200.5, 30.0] and good["customer"].tolist() == ["Lumen Optics", "Tern"]
    assert odd["reason"].tolist() == ["the same line twice", "no customer", "no day", "no order number"]
