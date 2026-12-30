from service.links import Link, Links, said


def grid(folder):
    links = Links(folder / "links.sqlite")
    links.add([Link("Feeder 12", "supplies", "Transformer 7", "map, page 3"), Link("Transformer 7", "serves", "Clinic North", "customer list"), Link("Transformer 7", "serves", "Bakery Lane", "customer list"),
               Link("Feeder 1", "supplies", "Transformer 9", "map, page 4"), Link("Transformer 9", "serves", "School", "customer list")])
    return links


def test_a_question_over_two_steps(tmp_path):
    links = grid(tmp_path)
    assert links.named("Who loses power if Feeder 12 is switched off?") == ["Feeder 12"]  # And not Feeder 1.
    found = said(links.around(["Feeder 12"]))
    assert "Transformer 7 serves Clinic North (customer list)" in found and "School" not in found
    assert len(links.around(["Feeder 12"], steps=1)) == 1


def test_the_way_from_one_to_another(tmp_path):
    links = grid(tmp_path)
    assert [link.other for link in links.way("Feeder 12", "Clinic North")] == ["Transformer 7", "Clinic North"]
    assert links.way("Clinic North", "Bakery Lane") is not None and links.way("Feeder 12", "School") is None and links.way("School", "School") == []


def test_a_circle_ends_and_a_large_one_stays_quick(tmp_path):
    links = Links(tmp_path / "links.sqlite")
    links.add([Link(f"T{n}", "feeds", f"T{(n + 1) % 3000}", "map") for n in range(3000)])
    assert len(links.around(["T0"], steps=5000, most=10_000)) == 3000
