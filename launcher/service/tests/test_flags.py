import json

from service.flags import Flags


def test_more_people_only_join_and_zero_is_off(tmp_path):
    file, people = tmp_path / "flags.json", [f"person {i}" for i in range(2000)]
    flags, before = Flags(file), set()
    assert not any(flags.on("search", p) for p in people)
    for share in (0, 5, 40, 100):
        file.write_text(json.dumps({"search": share}))
        now = {p for p in people if flags.on("search", p)}
        assert before <= now and abs(len(now) / 20 - share) < 3
        before = now
    for broken in ("", "[]", '{"search": true}', '{"search": "all"}'):
        file.write_text(broken)
        assert not flags.on("search", "person 1")
