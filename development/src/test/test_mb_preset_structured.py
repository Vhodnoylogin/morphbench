import unittest

from development.src.main.application.morphbench.morphs import select_preset_state

def _same(observed, expected):
    if type(observed) is not type(expected):
        return False
    if type(expected) is list:
        return len(observed) == len(expected) and all(_same(a, b) for a, b in zip(observed, expected))
    if type(expected) is dict:
        return (all(type(key) is str for key in observed) and observed.keys() == expected.keys()
                and all(_same(observed[key], expected[key]) for key in expected))
    return observed == expected


class TestPreset(unittest.TestCase):
    def test_mb_preset_structured(self):
        observed = select_preset_state(0, 0, 0, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(0, 0, 1, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(0, 1, 0, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(0, 1, 1, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(1, 0, 0, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(1, 0, 1, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(1, 1, 0, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(1, 1, 1, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Wide', -1], ['Tip', 2]])
        observed = select_preset_state(1, 1, 1, [['Up', 1]], [])
        assert _same(observed, [])
        observed = select_preset_state(1, 1, 0, [['Up', 1]], [])
        assert _same(observed, [['Up', 1]])
        observed = select_preset_state(1, 1, 1, [], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Wide', -1], ['Tip', 2]])
        observed = select_preset_state(1, 2, 1, [['Up', 1]], [['Wide', -1], ['Tip', 2]])
        assert _same(observed, [['Up', 1]])
