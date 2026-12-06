# ПК П2а (docs/plan-pk.md, решения 3, 14–17): когда в бою зовётся рассказчик. fatality -- падение
# за шаг движка (down/dead), story_reason -- плюс конец боя и слова игрока (переговоры, трюк).
from ai_dm.game.fatality import fatality, is_named, statuses
from ai_dm.game.fatality import story_reason as reason_of
from ai_dm.protocol.requests import ImproviseSpec, ParleySpec
from ai_dm.state.combat import CombatState, Group, Participant
from ai_dm.state.world import NPC


def story_reason(state, before, npcs, words, steps=()):
    return reason_of(state, before, npcs, words, steps)


PARLEY = ParleySpec(skill="intimidation", outcome="surrender", target="g1")
IMPROVISE = ImproviseSpec(
    skill="athletics", category="medium", effect="prone", target="g1", zone=""
)


def part(ref, side="enemies", group="goblins", status="active"):
    return Participant(ref=ref, side=side, group_id=group, status=status)


def combat(*parts, outcome=None):
    # группа goblins с лидером g1; вторая группа orcs с лидером o1
    groups = {"goblins": Group(leader_id="g1"), "orcs": Group(leader_id="o1")}
    return CombatState(
        id="c", zones=[], participants=list(parts), groups=groups, outcome=outcome
    )


def fall(state, before_state, npcs=None):
    return fatality(state, statuses(before_state), npcs or {})


def named(ref):
    return {ref: NPC(id=ref, name="Имя", named=True, means=["m"])}


def test_statuses_maps_ref_to_status():
    state = combat(part("hero", "heroes", "party"), part("g1", status="down"))
    assert statuses(state) == {"hero": "active", "g1": "down"}


def test_nobody_fell_is_not_fatality():
    state = combat(part("hero", "heroes", "party"), part("g1"))
    assert fall(state, state) is None


def test_last_enemy_down_is_last_enemy():
    before = combat(part("hero", "heroes", "party"), part("g1"))
    after = combat(part("hero", "heroes", "party"), part("g1", status="dead"))
    assert fall(after, before) == "last_enemy"


def test_enemy_down_when_others_only_surrendered_is_last_enemy():
    before = combat(part("g1"), part("g2", status="surrendered"))
    after = combat(part("g1", status="down"), part("g2", status="surrendered"))
    assert fall(after, before) == "last_enemy"


def test_named_npc_enemy_down_while_fight_goes_on_is_named_down():
    before = combat(part("g1"), part("g2"), part("g3"))
    after = combat(part("g1"), part("g2", status="down"), part("g3"))
    assert fall(after, before, named("g2")) == "named_down"


def test_group_leader_down_while_fight_goes_on_is_named_down():
    before = combat(part("g1"), part("g2"), part("g3"))
    after = combat(part("g1", status="dead"), part("g2"), part("g3"))
    assert fall(after, before) == "named_down"


def test_unnamed_not_leader_enemy_down_is_not_fatality():
    before = combat(part("g1"), part("g2"), part("g3"))
    after = combat(part("g1"), part("g2", status="dead"), part("g3"))
    assert fall(after, before) is None


def test_leader_of_second_group_down_is_named_down():
    before = combat(part("g1"), part("o1", group="orcs"), part("o2", group="orcs"))
    after = combat(part("g1"), part("o1", group="orcs", status="dead"), part("o2", group="orcs"))
    assert fall(after, before) == "named_down"


def test_non_leader_of_second_group_down_is_not_fatality():
    before = combat(part("g1"), part("o1", group="orcs"), part("o2", group="orcs"))
    after = combat(part("g1"), part("o1", group="orcs"), part("o2", group="orcs", status="dead"))
    assert fall(after, before) is None


def test_surrendered_leader_is_not_fatality():
    before = combat(part("g1"), part("g2"))
    after = combat(part("g1", status="surrendered"), part("g2"))
    assert fall(after, before) is None


def test_fled_named_npc_is_not_fatality():
    before = combat(part("g1"), part("g2"))
    after = combat(part("g1"), part("g2", status="fled"))
    assert fall(after, before, named("g2")) is None


def test_hero_down_is_ally_down():
    before = combat(part("hero", "heroes", "party"), part("g1"))
    after = combat(part("hero", "heroes", "party", status="down"), part("g1"))
    assert fall(after, before) == "ally_down"


def test_hero_dead_is_ally_down():
    before = combat(part("hero", "heroes", "party"), part("g1"))
    after = combat(part("hero", "heroes", "party", status="dead"), part("g1"))
    assert fall(after, before) == "ally_down"


def test_hero_who_lay_before_and_still_lies_is_not_fatality():
    # спасбросок от смерти без исхода: статус «down» прежний
    state = combat(part("hero", "heroes", "party", status="down"), part("g1"))
    assert fall(state, state) is None


def test_hero_who_lay_and_died_is_ally_down():
    before = combat(part("hero", "heroes", "party", status="down"), part("g1"))
    after = combat(part("hero", "heroes", "party", status="dead"), part("g1"))
    assert fall(after, before) == "ally_down"


def test_named_companion_on_hero_side_down_is_ally_down():
    before = combat(part("hero", "heroes", "party"), part("ally", "heroes", "party"), part("g1"))
    after = combat(
        part("hero", "heroes", "party"), part("ally", "heroes", "party", status="down"),
        part("g1"),
    )
    assert fall(after, before, named("ally")) == "ally_down"


def test_unnamed_hero_side_participant_down_is_ally_down():
    # призванное существо, наёмник: side == heroes, не именной (решение 16)
    before = combat(part("hero", "heroes", "party"), part("pet", "heroes", "party"), part("g1"))
    after = combat(
        part("hero", "heroes", "party"), part("pet", "heroes", "party", status="dead"),
        part("g1"),
    )
    assert fall(after, before) == "ally_down"


def test_is_named_by_npc_flag():
    state = combat(part("g2"))
    assert is_named(state, state.participants[0], named("g2")) is True


def test_is_named_false_for_plain_npc_not_leader():
    state = combat(part("g2"))
    npcs = {"g2": NPC(id="g2", name="Имя", named=False, means=["m"])}
    assert is_named(state, state.participants[0], npcs) is False


def test_is_named_by_group_leadership_without_npc():
    state = combat(part("g1"))
    assert is_named(state, state.participants[0], {}) is True


def test_story_reason_is_none_for_ordinary_turn():
    state = combat(part("hero", "heroes", "party"), part("g1"))
    assert story_reason(state, statuses(state), {}, None) is None


def test_story_reason_is_none_while_hero_is_dying():
    state = combat(part("hero", "heroes", "party", status="down"), part("g1"), outcome="hero_dying")
    assert story_reason(state, statuses(state), {}, None) is None


def test_story_reason_victory_without_fall_is_combat_end():
    # все враги сбежали или сдались: никто не пал, но бой кончился (решение 14)
    state = combat(part("g1", status="fled"), outcome="victory")
    assert story_reason(state, statuses(state), {}, None) == "combat_end"


def test_story_reason_ended_by_master_is_combat_end():
    state = combat(part("g1", status="surrendered"), part("g2"), outcome="ended_by_master")
    assert story_reason(state, statuses(state), {}, None) == "combat_end"


def test_story_reason_hero_fled_is_combat_end():
    state = combat(part("hero", "heroes", "party", status="fled"), part("g1"), outcome="fled")
    assert story_reason(state, statuses(state), {}, None) == "combat_end"


def test_story_reason_fatality_beats_combat_end():
    before = combat(part("g1"))
    after = combat(part("g1", status="dead"), outcome="victory")
    assert story_reason(after, statuses(before), {}, None) == "last_enemy"


def test_story_reason_parley_words_is_parley():
    state = combat(part("g1"))
    assert story_reason(state, statuses(state), {}, PARLEY) == "parley"


def test_story_reason_improvise_words_is_improvise():
    state = combat(part("g1"))
    assert story_reason(state, statuses(state), {}, IMPROVISE) == "improvise"


def test_story_reason_fatality_beats_words():
    before = combat(part("hero", "heroes", "party"), part("g1"))
    after = combat(part("hero", "heroes", "party", status="down"), part("g1"))
    assert story_reason(after, statuses(before), {}, PARLEY) == "ally_down"


def test_story_reason_parley_menu_step_is_parley():
    state = combat(part("g1"))
    steps = ["parley:g1:intimidation:surrender"]
    assert story_reason(state, statuses(state), {}, None, steps) == "parley"


def test_story_reason_other_menu_steps_are_not_a_reason():
    state = combat(part("g1"))
    steps = ["move:hall", "attack:longsword:g1", "end_turn"]
    assert story_reason(state, statuses(state), {}, None, steps) is None
