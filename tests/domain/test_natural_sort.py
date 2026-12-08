from domain.natural_sort import natural_key


def test_natural_order():
    names = ["Lession_10", "Lession_2", "Lession_1", "Lession_12", "Lession_11", "Lession_9"]
    assert sorted(names, key=natural_key) == ["Lession_1", "Lession_2", "Lession_9", "Lession_10", "Lession_11", "Lession_12"]
