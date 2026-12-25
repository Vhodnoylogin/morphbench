import unittest

from development.src.main.application.morphbench.morphs import select_preset_state


class TestPreset(unittest.TestCase):
    def test_mb_preset_integer(self):
        observed = select_preset_state(0, 0, 0, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(0, 0, 1, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(0, 1, 0, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(0, 1, 1, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(1, 0, 0, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(1, 0, 1, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(1, 1, 0, 1, 2)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(1, 1, 1, 1, 2)
        assert type(observed) is int and observed == 2
        observed = select_preset_state(1, 1, 1, 1, 0)
        assert type(observed) is int and observed == 0
        observed = select_preset_state(1, 1, 0, 1, 0)
        assert type(observed) is int and observed == 1
        observed = select_preset_state(1, 1, 1, 0, 2)
        assert type(observed) is int and observed == 2
        observed = select_preset_state(1, 2, 1, 1, 2)
        assert type(observed) is int and observed == 1
