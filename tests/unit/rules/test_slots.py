from ai_dm.rules.slots import (
    free_circles,
    has_slot,
    is_slot,
    restore_slot,
    slot_circle,
    slot_id,
    slot_pool,
    slot_pools,
    spend_slot,
)
from ai_dm.state.creature import ResourcePool


def pools():
    return {
        "spell_slot:1": ResourcePool(current=2, max=2),
        "spell_slot:2": ResourcePool(current=0, max=1),
        "spell_slot:3": ResourcePool(current=1, max=1),
        "rage": ResourcePool(current=2, max=2),
    }


def test_names():
    assert slot_id(3) == "spell_slot:3"
    assert is_slot("spell_slot:3")
    assert not is_slot("rage")
    assert slot_circle("spell_slot:7") == 7


def test_slot_pools_only_slots():
    found = slot_pools(pools())
    assert sorted(found) == [1, 2, 3]
    assert found[1].current == 2


def test_has_and_free():
    res = pools()
    assert has_slot(res, 1)
    assert not has_slot(res, 2)
    assert not has_slot(res, 4)
    assert free_circles(res) == [1, 3]
    assert slot_pool(res, 4) is None


def test_spend_and_restore():
    res = pools()
    spend_slot(res, 1)
    assert res["spell_slot:1"].current == 1
    restore_slot(res, 2)
    assert res["spell_slot:2"].current == 1
    restore_slot(res, 5)
    assert res["spell_slot:5"].current == 1
    assert res["spell_slot:5"].max == 0
