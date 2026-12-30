import json

import pytest


def test_a_wrong_type_names_its_line(tmp_path):
    pytest.importorskip("msgspec")
    from service.pipelines.read_fast import rows

    file = tmp_path / "papers.jsonl"
    file.write_text(json.dumps({"paper": "a", "page": 1, "text": "x"}) + "\n" + json.dumps({"paper": "a", "page": "one", "text": "x"}) + "\n")
    with pytest.raises(ValueError, match="line 2"):
        list(rows(file))
