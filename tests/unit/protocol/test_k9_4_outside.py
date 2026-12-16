# К9.4а (docs/plan-k9.md) вне боя: Оживление мёртвых возвращает NPC, умершего до 10 дней назад,
# со штрафом −4 к d20, который снижается на 1 в сутки; Высшее восстановление снимает степень
# истощения; Огненный щит даёт сопротивление по выбранному щиту; Свобода перемещения снимает
# магический паралич.
import sys
from pathlib import Path

import game_kit  # noqa: F401  (добавляет в sys.path соседние kit-ы)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "combat"))

from test_k3b_p4_minions_revive_outside import DAY, cast_plain, dead_npc, reviver  # noqa: E402

from ai_dm.protocol.decision import Invalid  # noqa: E402
from ai_dm.rules.modifiers.effects import EffectSource  # noqa: E402
from ai_dm.rules.roll_pipeline import RollRequest  # noqa: E402
from ai_dm.state.creature import AppliedCondition, ResourcePool  # noqa: E402


def caster(registry, *spells):
    bundle = reviver(registry, *spells)
    resources = bundle.heroes[0].creature.resources
    resources["spell_slot:4"] = ResourcePool(current=2, max=2)
    resources["spell_slot:5"] = ResourcePool(current=2, max=2)
    return bundle


def raise_dead(registry, cfg, bundle):
    return cast_plain(registry, cfg, bundle, "raise_dead", 5, target="orc")


def penalty(npc, now_s):
    request = RollRequest(kind="save", actor=npc.creature, ability="con", now_s=now_s)
    return sum(m.flat for m in EffectSource().modifiers(request, None))


def test_raise_dead_returns_an_npc_dead_for_nine_days(registry, cfg):
    bundle = caster(registry, "raise_dead")
    npc = dead_npc(bundle, 9 * DAY)
    raise_dead(registry, cfg, bundle)
    assert npc.status == "alive"
    assert npc.creature.hp_current == 1


def test_raise_dead_refuses_a_body_older_than_ten_days(registry, cfg):
    bundle = caster(registry, "raise_dead")
    npc = dead_npc(bundle, 10 * DAY + 60)
    _, decision = raise_dead(registry, cfg, bundle)
    assert isinstance(decision, Invalid)
    assert "10 дней" in decision.message
    assert npc.status == "dead"


def test_revivify_still_refuses_a_body_older_than_a_minute(registry, cfg):
    bundle = caster(registry)
    dead_npc(bundle, 2 * DAY)
    _, decision = cast_plain(registry, cfg, bundle, "revivify", 3, target="orc")
    assert isinstance(decision, Invalid)
    assert "минуты" in decision.message


def test_raised_npc_has_minus_four_to_d20_falling_by_one_a_day(registry, cfg):
    bundle = caster(registry, "raise_dead")
    npc = dead_npc(bundle, DAY)
    raise_dead(registry, cfg, bundle)
    now = bundle.world.clock.now_s
    assert penalty(npc, now) == -4
    assert penalty(npc, now + DAY) == -3
    assert penalty(npc, now + 4 * DAY) == 0


def test_revivify_gives_no_penalty(registry, cfg):
    bundle = caster(registry)
    npc = dead_npc(bundle, 30)
    cast_plain(registry, cfg, bundle, "revivify", 3, target="orc")
    assert penalty(npc, bundle.world.clock.now_s) == 0


def test_greater_restoration_removes_one_exhaustion_level(registry, cfg):
    bundle = caster(registry, "greater_restoration")
    hero = bundle.heroes[0]
    hero.creature.exhaustion = 2
    _, decision = cast_plain(registry, cfg, bundle, "greater_restoration", 5, target="hero")
    assert hero.creature.exhaustion == 1
    assert any("истощения" in line for line in decision.log)


def test_greater_restoration_prefers_petrified_over_exhaustion(registry, cfg):
    bundle = caster(registry, "greater_restoration")
    hero = bundle.heroes[0]
    hero.creature.exhaustion = 1
    hero.creature.conditions.append(AppliedCondition(id="petrified"))
    cast_plain(registry, cfg, bundle, "greater_restoration", 5, target="hero")
    assert hero.creature.conditions == []
    assert hero.creature.exhaustion == 1


def test_fire_shield_chill_resists_fire(registry, cfg):
    bundle = caster(registry, "fire_shield")
    cast_plain(registry, cfg, bundle, "fire_shield", 4, target="hero", variant="cold")
    effects = bundle.heroes[0].creature.active_effects
    assert {"kind": "resist", "type": "fire"} in [
        {"kind": e.kind, "type": e.params.get("damage_type")} for e in effects
    ]


def test_freedom_of_movement_drops_magic_paralysis(registry, cfg):
    bundle = caster(registry, "freedom_of_movement")
    hero = bundle.heroes[0]
    hero.creature.conditions.append(AppliedCondition(id="paralyzed", source="hold_person"))
    hero.creature.conditions.append(AppliedCondition(id="restrained", source="net"))
    cast_plain(registry, cfg, bundle, "freedom_of_movement", 4, target="hero")
    assert [c.id for c in hero.creature.conditions] == ["restrained"]
