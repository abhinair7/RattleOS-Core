from concurrent.futures import ThreadPoolExecutor

from service.background import Line


def test_the_same_thing_is_put_in_line_once(tmp_path):
    line, done = Line(tmp_path / "line.db"), []
    assert line.put("mail", {"to": "Tern"}, "order-7") and not line.put("mail", {"to": "Tern"}, "order-7")
    assert line.work({"mail": done.append}) and not line.work({"mail": done.append})
    assert done == [{"to": "Tern"}] and not line.put("mail", {"to": "Tern"}, "order-7")  # Also after it was done.


def test_a_worker_that_stops_loses_nothing(tmp_path):
    line = Line(tmp_path / "line.db", lasts=0)
    line.put("mail", 1)
    assert line.take().tries == 1  # It stops here, and never says that it's done.
    done = []
    assert Line(tmp_path / "line.db").work({"mail": done.append}) and done == [1]


def test_what_keeps_failing_goes_aside_and_the_next_one_gets_its_turn(tmp_path):
    line, done = Line(tmp_path / "line.db", tries=2, wait=0), []
    line.put("broken", 1)
    line.put("fine", 2)

    def broken(given):
        raise ValueError("no such address")

    while line.work({"broken": broken, "fine": done.append}):
        pass
    assert done == [2] and line.view()["aside"] == 1 and line.view()["waiting"] == 0


def test_two_workers_never_take_the_same_one(tmp_path):
    line = Line(tmp_path / "line.db")
    for i in range(40):
        line.put("n", i)
    with ThreadPoolExecutor(8) as pool:
        got = [j.given for j in pool.map(lambda _: line.take(), range(40))]
    assert sorted(got) == list(range(40)) and line.take() is None
