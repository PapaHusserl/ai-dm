# Шаг 262, П3, Р28 (решение 49): опутанный сетью ловушки герой в бою вырывается действием.
# Ожидаемый API (предположение доебы): герой с AppliedCondition(id="restrained",
#   source="trap:falling_net", dc=10) видит в available_actions строку «Вырваться: Падающая сеть
#   (Сила, Атлетика, СЛ 10)» (kind "escape", cost "action"; id не фиксирован -- ищем по подписи);
#   perform: проверка Атлетики героя против dc состояния, действие тратится; успех -- состояние
#   снято, провал -- на месте. Без состояния от ловушки строки нет.
from combat_kit import ScriptedRng, creature, make_engine, make_fighter, mon, turn

from ai_dm.rules.derived import skill_bonus
from ai_dm.rules.modifiers.base import Modifier
from ai_dm.state.creature import AppliedCondition

LABEL = "Вырваться: Падающая сеть (Сила, Атлетика, СЛ 10)"


def netted_engine(registry, cfg, total=None, source="trap:falling_net"):
    hero = make_fighter(registry)
    face = 10 if total is None else total - skill_bonus(hero, registry, "athletics")
    engine = make_engine(
        registry, cfg, heroes=[hero], rng=ScriptedRng(d20=[face]),
        monsters=[mon("goblin_1", "goblin_warrior", "hall")],
    )
    creature(engine, "hero").conditions.append(
        AppliedCondition(id="restrained", source=source, dc=10)
    )
    return engine


def escape_options(engine):
    return [o for o in engine.available_actions("hero") if o.label == LABEL]


def restrained(engine):
    return [c for c in creature(engine, "hero").conditions if c.id == "restrained"]


def test_trap_net_escape_is_offered_with_the_dc_in_the_label(registry, cfg):
    assert len(escape_options(netted_engine(registry, cfg))) == 1


def test_trap_net_escape_costs_the_action(registry, cfg):
    assert [o.cost for o in escape_options(netted_engine(registry, cfg))] == ["action"]


def test_trap_net_escape_is_not_offered_without_the_action(registry, cfg):
    engine = netted_engine(registry, cfg)
    turn(engine, "hero").action = False
    assert escape_options(engine) == []


def test_no_escape_line_without_a_trap_condition(registry, cfg):
    engine = netted_engine(registry, cfg, source="hero")
    assert not [o for o in engine.available_actions("hero") if o.label.startswith("Вырваться")]


def test_successful_escape_removes_the_restraint(registry, cfg):
    engine = netted_engine(registry, cfg, total=10)
    engine.perform("hero", escape_options(engine)[0].id)
    assert restrained(engine) == []


def test_failed_escape_keeps_the_restraint(registry, cfg):
    engine = netted_engine(registry, cfg, total=9)
    engine.perform("hero", escape_options(engine)[0].id)
    assert len(restrained(engine)) == 1


def escape_log(engine):
    engine.perform("hero", escape_options(engine)[0].id)
    return engine.state.log


def test_failed_escape_logs_the_roll_line_and_no_freed_line(registry, cfg):
    # Р31 (п. 52): «<имя>: вырывается из ловушки: <бросок>», без строки «свободен»
    engine = netted_engine(registry, cfg, total=9)
    name = engine.name("hero")
    log = escape_log(engine)
    assert sum(line.startswith(f"{name}: вырывается из ловушки: ") for line in log) == 1
    assert not any("свободен" in line for line in log)


def test_successful_escape_logs_the_roll_line_then_the_freed_line(registry, cfg):
    engine = netted_engine(registry, cfg, total=10)
    name = engine.name("hero")
    log = escape_log(engine)
    at = next(i for i, line in enumerate(log) if "вырывается из ловушки: " in line)
    assert log[at].startswith(f"{name}: вырывается из ловушки: ")
    assert log[at + 1] == f"  {name} свободен"


def test_escape_roll_line_shows_the_check_against_the_dc(registry, cfg):
    engine = netted_engine(registry, cfg, total=10)
    line = next(line for line in escape_log(engine) if "вырывается из ловушки" in line)
    assert "против СЛ 10" in line


class PlusOne:
    # источник модификаторов движка: +1 к любой проверке
    id = "plus_one"

    def modifiers(self, request, registry):
        return [Modifier(source="plus_one", flat=1)]


def test_trap_escape_check_goes_through_the_engine_modifier_registry(registry, cfg):
    engine = netted_engine(registry, cfg, total=9)
    engine.modifiers.register(PlusOne())
    engine.perform("hero", escape_options(engine)[0].id)
    assert restrained(engine) == []


def test_escape_spends_the_action_on_success_and_on_failure(registry, cfg):
    for total in (9, 10):
        engine = netted_engine(registry, cfg, total=total)
        engine.perform("hero", escape_options(engine)[0].id)
        assert turn(engine, "hero").action is False
