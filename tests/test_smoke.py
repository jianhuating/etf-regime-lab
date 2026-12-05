"""Hand-calculated oracle and causality checks for the synthetic smoke test."""

from scripts.smoke import simulate

CLOSES = [2, 4, 8, 4, 4, 8]


def test_hand_calculated_path():
    rows = simulate(CLOSES)
    assert [row["average"] for row in rows] == [None, 3, 6, 6, 4, 6]
    assert [row["signal"] for row in rows] == [0, 1, 1, 0, 0, 1]
    assert [row["exposure"] for row in rows] == [0, 0, 1, 1, 0, 0]
    assert [row["return"] for row in rows] == [0, 0, 1, -0.5, 0, 0]
    assert [row["equity"] for row in rows] == [1, 1, 2, 1, 1, 1]


def test_prefix_is_independent_of_future_closes():
    full = simulate(CLOSES)
    for length in range(len(CLOSES) + 1):
        assert simulate(CLOSES[:length]) == full[:length]
