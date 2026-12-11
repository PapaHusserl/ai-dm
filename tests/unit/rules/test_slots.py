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


# КМ2: ячейки договора -- свой пул pact_slot:N, тратятся первыми


def mixed():
    return {
        "spell_slot:1": ResourcePool(current=1, max=2),
        "spell_slot:2": ResourcePool(current=0, max=1),
        "pact_slot:2": ResourcePool(current=1, max=2),
    }


def test_pact_names():
    from ai_dm.rules.slots import pact_id

    assert pact_id(2) == "pact_slot:2"
    assert is_slot("pact_slot:2")
    assert slot_circle("pact_slot:3") == 3


def test_pact_pools_apart_from_slot_pools():
    from ai_dm.rules.slots import pact_pools

    res = mixed()
    assert sorted(slot_pools(res)) == [1, 2]
    assert sorted(pact_pools(res)) == [2]


def test_pact_counts_as_free_circle():
    res = mixed()
    assert has_slot(res, 2)
    assert free_circles(res) == [1, 2]


def test_spend_takes_pact_first_then_plain():
    res = mixed()
    res["spell_slot:2"].current = 1
    spend_slot(res, 2)
    assert (res["pact_slot:2"].current, res["spell_slot:2"].current) == (0, 1)
    spend_slot(res, 2)
    assert res["spell_slot:2"].current == 0


def test_slot_pool_points_to_pact_while_it_has_slots():
    res = mixed()
    assert slot_pool(res, 2) is res["pact_slot:2"]
    res["pact_slot:2"].current = 0
    assert slot_pool(res, 2) is res["spell_slot:2"]


def test_slot_pool_falls_back_to_spent_pact_without_plain():
    res = {"pact_slot:3": ResourcePool(current=0, max=2)}
    assert slot_pool(res, 3) is res["pact_slot:3"]
    assert not has_slot(res, 3)


def test_restore_goes_to_plain_pool():
    res = mixed()
    restore_slot(res, 2)
    assert (res["spell_slot:2"].current, res["pact_slot:2"].current) == (1, 1)
