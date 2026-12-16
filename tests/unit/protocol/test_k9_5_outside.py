# К9.5 (docs/plan-k9.md, решение 10) вне боя: Защита от смерти вешает метку на 8 ч, Превращение
# даёт герою облик выбранного зверя на концентрации (временные хиты = хиты зверя).
import game_kit  # noqa: F401  (добавляет в sys.path соседние kit-ы)
from test_k3b_p4_minions_revive_outside import cast_plain, reviver

from ai_dm.protocol.decision import Invalid
from ai_dm.rules import wild_shape
from ai_dm.state.creature import ResourcePool


def caster(registry, *spells):
    bundle = reviver(registry, *spells)
    hero = bundle.heroes[0]
    hero.sheet.classes[0].level = 7
    hero.creature.resources["spell_slot:4"] = ResourcePool(current=2, max=2)
    return bundle


def test_death_ward_marks_hero_for_eight_hours(registry, cfg):
    bundle = caster(registry, "death_ward")
    _, decision = cast_plain(registry, cfg, bundle, "death_ward", 4, target="hero")
    assert not isinstance(decision, Invalid)
    (ward,) = [e for e in bundle.heroes[0].creature.active_effects if e.kind == "death_ward"]
    assert ward.expires.value == bundle.world.clock.now_s + 8 * 3600


def test_polymorph_self_takes_chosen_beast(registry, cfg):
    bundle = caster(registry, "polymorph")
    _, decision = cast_plain(registry, cfg, bundle, "polymorph", 4, target="hero", variant="wolf")
    assert not isinstance(decision, Invalid)
    hero = bundle.heroes[0]
    assert wild_shape.form_id(hero) == "wolf"
    assert hero.creature.hp_temp == registry.get("monster", "wolf").hp
    assert hero.creature.concentration.spell_id == "polymorph"


def test_polymorph_needs_a_beast_and_self(registry, cfg):
    bundle = caster(registry, "polymorph")
    _, decision = cast_plain(registry, cfg, bundle, "polymorph", 4, target="hero", variant="")
    assert isinstance(decision, Invalid) and decision.code == "bad_variant"
    assert "wolf" in decision.message
    _, decision = cast_plain(registry, cfg, bundle, "polymorph", 4, target="orc", variant="wolf")
    assert isinstance(decision, Invalid) and decision.code == "bad_target"
    assert bundle.heroes[0].creature.resources["spell_slot:4"].current == 2
