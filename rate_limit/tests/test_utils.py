import pytest

from rate_limit import utils
from rate_limit.utils import get_count, increment_count


class FakeClock:
    """Horloge contrôlée, substituée au module `time` dans `utils` (qui n'en utilise que `time()`)."""

    def __init__(self, now):
        self.now = now

    def time(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = FakeClock(now=1000.0)
    monkeypatch.setattr(utils, "time", clock)
    return clock


def test_counters_are_isolated_per_key():
    increment_count("user:1")
    increment_count("user:1")
    increment_count("user:2")

    assert get_count("user:1") == 2
    assert get_count("user:2") == 1


def test_previous_sub_window_counts_in_proportion_of_what_remains(settings, clock):
    settings.RATELIMIT = {"WINDOW_SECONDS": 100}

    clock.now = 1000.0  # début d'une sous-fenêtre
    for _ in range(4):
        increment_count("user:1")

    assert get_count("user:1") == 4

    clock.now = 1125.0  # un quart de la sous-fenêtre suivante écoulé : il reste 3/4 de la rafale
    assert get_count("user:1") == pytest.approx(3.0)

    clock.now = 1175.0
    assert get_count("user:1") == pytest.approx(1.0)

    clock.now = 1200.0  # deux sous-fenêtres plus loin : la rafale est entièrement sortie
    assert get_count("user:1") == 0


def test_burst_still_counts_after_a_sub_window_change(settings, clock):
    """Ce qu'une fenêtre fixe laissait passer : une rafale en fin de fenêtre, puis une autre juste après."""
    settings.RATELIMIT = {"WINDOW_SECONDS": 100}

    clock.now = 1095.0  # fin d'une sous-fenêtre
    for _ in range(10):
        increment_count("user:1")

    clock.now = 1105.0  # juste après la bascule : le compteur ne repart pas de zéro
    assert get_count("user:1") == pytest.approx(9.5)
