# Шаг К10.8 «Коготь упыря» (docs/plan-k10.md, п. 8, BACKLOG 58): тактика монстра берёт одиночное
#   действие с on_hit (не из мультиатаки), если рядом есть подходящая цель.
#   combat/actions/rider_pick.py: pick(engine, options, ref) -> id опции | None. Только монстры.
#   Цель подходит: в зоне бьющего, боеспособна, ещё без состояния on_hit.condition,
#   не rider_blocked (exempt по виду/типу, 0 HP, размер), impose_blocker для состояния -- None.
#   Из подходящих -- слабейшая (меньше hp, ничья -- меньший ref). Нет подходящих -- None.
#   EngineTactics.choose_turn: pick после pick_early и до мультиатаки; поссорившийся -- тоже.
#   ghast.yaml: порядок как в SRD -- Укус, затем Коготь.
# Герой-воин -- человек (hero, 12 HP), маг -- эльф (wiz, 8 HP).
from combat_kit import (
    ScriptedRng,
    bite,
    creature,
    custom_registry,
    make_engine,
    make_fighter,
    make_wizard,
    mon,
    set_hp,
)
from test_k5_p4_druid import shaped

from ai_dm.combat.controllers import EngineTactics
from ai_dm.state.creature import ActiveEffect, AppliedCondition

CLAW_ON_HERO = "attack:коготь:hero"
BITE_ON_HERO = "attack:укус:hero"
PARALYZE = {"condition": "paralyzed", "save": "con", "dc": 10, "duration": "target_turn"}


def registry_with_targets(registry):
    # zed -- нежить, ward -- иммунитет к парализации, оба на стороне героев
    return custom_registry(
        registry,
        zed={"creature_type": "undead", "hp": 30},
        ward={"condition_immunities": ["paralyzed"], "hp": 30},
        mate={"hp": 30},
    )


def arena(registry, cfg, attacker="ghoul", heroes=None, extra=()):
    # упырь (или другой монстр) в зале; по умолчанию против героя-человека в зале
    return make_engine(
        registry_with_targets(registry), cfg,
        heroes=[make_fighter(registry)] if heroes is None else heroes,
        rng=ScriptedRng(), monsters=[mon(attacker, attacker, "hall"), *extra],
    )


def ally(ref, monster, zone="hall"):
    return mon(ref, monster, zone, side="heroes", group="allies")


def paralyze(engine, ref):
    creature(engine, ref).conditions.append(AppliedCondition(id="paralyzed", source="x"))


def options(engine, ref="ghoul"):
    return engine.available_actions(ref)


def pick(engine, ref="ghoul"):
    from ai_dm.combat.actions.rider_pick import pick as pick_rider

    return pick_rider(engine, options(engine, ref), ref)


def choose(engine, ref="ghoul"):
    return EngineTactics(engine).choose_turn(options(engine, ref), ref)


# --- упырь (мультиатака Укус x2, Коготь с on_hit) ---

def test_ghoul_picks_the_claw_on_an_unparalyzed_human(registry, cfg):
    assert pick(arena(registry, cfg)) == CLAW_ON_HERO


def test_ghoul_turn_takes_the_claw_before_the_multiattack(registry, cfg):
    assert choose(arena(registry, cfg)) == CLAW_ON_HERO


def test_ghoul_takes_the_multiattack_against_a_paralyzed_target(registry, cfg):
    engine = arena(registry, cfg)
    paralyze(engine, "hero")
    assert (pick(engine), choose(engine)) == (None, "multiattack")


def test_ghoul_takes_the_multiattack_against_an_elf(registry, cfg):
    engine = arena(registry, cfg, heroes=[make_wizard(registry)])
    assert (pick(engine), choose(engine)) == (None, "multiattack")


def test_ghoul_takes_the_multiattack_against_the_undead(registry, cfg):
    engine = arena(registry, cfg, heroes=[], extra=[ally("zed", "zed")])
    assert (pick(engine), choose(engine)) == (None, "multiattack")


def test_ghoul_takes_the_multiattack_against_a_target_immune_to_paralysis(registry, cfg):
    engine = arena(registry, cfg, heroes=[], extra=[ally("ward", "ward")])
    assert (pick(engine), choose(engine)) == (None, "multiattack")


def test_two_enemies_the_unparalyzed_one_gets_the_claw(registry, cfg):
    engine = arena(registry, cfg, heroes=[make_fighter(registry), make_fighter(registry, "hero2")])
    paralyze(engine, "hero")
    assert pick(engine) == "attack:коготь:hero2"


def test_two_suitable_enemies_the_weakest_gets_the_claw(registry, cfg):
    engine = arena(registry, cfg, heroes=[make_fighter(registry), make_fighter(registry, "hero2")])
    set_hp(engine, "hero2", 5)
    assert pick(engine) == "attack:коготь:hero2"


def test_equal_hp_the_smaller_ref_gets_the_claw(registry, cfg):
    engine = arena(registry, cfg, heroes=[make_fighter(registry, "hero2"), make_fighter(registry)])
    assert pick(engine) == CLAW_ON_HERO


def test_blocked_weaker_target_is_skipped_for_a_stronger_one(registry, cfg):
    # маг-эльф слабее, но под exempt: Коготь достаётся герою
    engine = arena(registry, cfg, heroes=[make_wizard(registry), make_fighter(registry)])
    assert pick(engine) == CLAW_ON_HERO


def test_target_in_a_neighbour_zone_gives_none(registry, cfg):
    engine = arena(registry, cfg, heroes=[(make_fighter(registry), "door")])
    assert pick(engine) is None


def test_downed_target_gives_none(registry, cfg):
    engine = arena(registry, cfg)
    set_hp(engine, "hero", 0)
    engine.part("hero").status = "down"
    assert pick(engine) is None


# --- вурдалак (без мультиатаки, порядок SRD: Укус, Коготь) ---

def test_ghast_takes_the_claw_against_a_human(registry, cfg):
    assert choose(arena(registry, cfg, "ghast"), "ghast") == CLAW_ON_HERO


def test_ghast_takes_the_claw_against_an_elf(registry, cfg):
    # у вурдалака exempt только undead
    engine = arena(registry, cfg, "ghast", heroes=[make_wizard(registry)])
    assert choose(engine, "ghast") == "attack:коготь:wiz"


def test_ghast_bites_a_paralyzed_target(registry, cfg):
    engine = arena(registry, cfg, "ghast")
    paralyze(engine, "hero")
    assert choose(engine, "ghast") == BITE_ON_HERO


def test_ghast_bites_the_undead(registry, cfg):
    engine = arena(registry, cfg, "ghast", heroes=[], extra=[ally("zed", "zed")])
    assert choose(engine, "ghast") == "attack:укус:zed"


# --- поссорившийся ---

def test_quarreling_ghoul_picks_the_claw_on_a_mate(registry, cfg):
    mate = mon("mate", "mate", "hall")
    engine = arena(registry, cfg, extra=[mate])
    engine.creature("ghoul").active_effects.append(
        ActiveEffect(id="quarreling", source="hero", kind="flag"),
    )
    assert choose(engine) == "attack:коготь:mate"


# --- действия без on_hit или вне pick ---

def test_monster_without_a_rider_gets_none(registry, cfg):
    reg = custom_registry(registry, dummy={"actions": [bite()], "multiattack": []})
    engine = make_engine(
        reg, cfg, heroes=[make_fighter(registry)], rng=ScriptedRng(),
        monsters=[mon("dummy", "dummy", "hall")],
    )
    assert pick(engine, "dummy") is None


def test_earth_elemental_ranged_rider_is_not_picked(registry, cfg):
    # Метание камня с on_hit -- дальнее: pick молчит, мультиатака как раньше
    engine = arena(registry, cfg, "earth_elemental")
    assert (pick(engine, "earth_elemental"), choose(engine, "earth_elemental")) == (
        None, "multiattack",
    )


def test_wolf_still_bites_its_only_attack(registry, cfg):
    engine = arena(registry, cfg, "wolf")
    assert choose(engine, "wolf") == "attack:укус:hero"


def test_rider_inside_the_multiattack_is_not_picked(registry, cfg):
    # on_hit у действия, которое входит в мультиатаку, -- мультиатака, не одиночный выбор
    biting = bite(on_hit=PARALYZE)
    reg = custom_registry(
        registry, dummy={"actions": [biting], "multiattack": [{"action": "Bite", "count": 2}]},
    )
    engine = make_engine(
        reg, cfg, heroes=[make_fighter(registry)], rng=ScriptedRng(),
        monsters=[mon("dummy", "dummy", "hall")],
    )
    assert (pick(engine, "dummy"), choose(engine, "dummy")) == (None, "multiattack")


def test_target_warded_against_the_attacker_gets_none(registry, cfg):
    # on_hit frightened, цель под Защитой от зла и добра против нежити: состояние не ляжет
    reg = custom_registry(
        registry, dummy={
            "creature_type": "undead", "multiattack": [],
            "actions": [bite(on_hit={"condition": "frightened", "save": "wis", "dc": 10,
                                     "duration": "target_turn"})],
        },
    )
    engine = make_engine(
        reg, cfg, heroes=[make_fighter(registry)], rng=ScriptedRng(),
        monsters=[mon("dummy", "dummy", "hall")],
    )
    creature(engine, "hero").active_effects.append(
        ActiveEffect(id="protection_evil_and_good", source="hero", kind="ward",
                     params={"tags": "undead"}),
    )
    assert pick(engine, "dummy") is None


# --- разбор списка вариантов ---

def test_non_melee_option_before_the_claw_is_skipped(registry, cfg):
    engine = arena(registry, cfg)
    opts = options(engine)
    claw = next(o for o in opts if o.id == CLAW_ON_HERO)
    from ai_dm.combat.actions.rider_pick import pick as pick_rider

    other = [o for o in opts if o.kind in ("multiattack", "dash")]
    assert pick_rider(engine, [*other, claw], "ghoul") == CLAW_ON_HERO


def test_option_on_a_target_outside_the_zone_is_skipped(registry, cfg):
    engine = arena(registry, cfg, heroes=[(make_fighter(registry), "door")])
    engine2 = arena(registry, cfg)
    claw = next(o for o in options(engine2) if o.id == CLAW_ON_HERO)
    far = claw.model_copy(update={"params": {**claw.params, "target": "hero"}})
    from ai_dm.combat.actions.rider_pick import pick as pick_rider

    assert pick_rider(engine, [far], "ghoul") is None


def test_duplicate_claw_option_on_one_target_keeps_the_first(registry, cfg):
    engine = arena(registry, cfg)
    claw = next(o for o in options(engine) if o.id == CLAW_ON_HERO)
    from ai_dm.combat.actions.rider_pick import pick as pick_rider

    twin = claw.model_copy(update={"id": "claw-twin"})
    assert pick_rider(engine, [claw, twin], "ghoul") == CLAW_ON_HERO


# --- герой ---

def test_hero_gets_none(registry, cfg):
    engine = arena(registry, cfg)
    assert pick(engine, "hero") is None


def test_hero_in_wild_shape_gets_none(registry, cfg):
    # Дикий облик -- волк с Укусом (on_hit prone): герой остаётся героем
    engine = shaped(registry, cfg)
    assert pick(engine, "hero") is None
