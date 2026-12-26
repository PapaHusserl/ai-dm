from ai_dm.combat import (
    aura,
    barriers,
    blink,
    disarm,
    downed,
    end,
    initiative,
    life_aura,
    offhand,
    roles,
    sentries,
    shove,
    sneak,
    stealth,
    summons,
    tempo,
    zone_effects,
)
from ai_dm.combat.actions import (
    attack,
    banish,
    barbarian,
    bard,
    breath,
    brutal,
    cast,
    cast_conditions,
    cast_lasting,
    cleric,
    conjured,
    control,
    dispel_evil,
    druid,
    features,
    fighter,
    improvise,
    item,
    metamagic,
    monk,
    monk_auto,
    monk_focus,
    move,
    multiattack,
    orders,
    paladin,
    paladin_channel,
    parley,
    polymorph,
    rebuke,
    recharge,
    rogue,
    sorcerer,
    standard,
    telekinesis,
    warlock,
)
from ai_dm.combat.actions.attack import roll_damage, split_dice
from ai_dm.combat.actions.cast_support import TARGETABLE
from ai_dm.combat.available import ActionOption, list_options
from ai_dm.combat.controllers import AutoHeroController, EngineTactics
from ai_dm.combat.monster_traits import PackTacticsSource
from ai_dm.combat.setup import CombatSetupError, validate_start
from ai_dm.combat.zones import CoverSource, ElevationSource
from ai_dm.core.events import DomainEvent
from ai_dm.rules import dark_luck, divine, indomitable, natural_recovery, paladin_aura
from ai_dm.rules.auto_flags import apply_events
from ai_dm.rules.cast_checks import default_cast_check_registry
from ai_dm.rules.creatures import hp_label, live_effects, magic_blocked
from ai_dm.rules.damage import DamageResult, apply_damage
from ai_dm.rules.derived import ability_modifier, armor_class, gear_ac, saving_throw_parts
from ai_dm.rules.modifiers import default_modifier_registry
from ai_dm.rules.modifiers.conditions import with_implied
from ai_dm.rules.names import ABILITY_SHORT
from ai_dm.rules.results import Rejected
from ai_dm.rules.roll_pipeline import RollRequest, roll
from ai_dm.state.combat import DecisionPoint, MoveRecord, TurnState
from ai_dm.state.creature import CreatureState


class CombatRoundLimit(RuntimeError):
    pass


# состояния, которые защита от существ не даёт наложить
WARDED = ("charmed", "frightened")


# вид варианта -> функция, которая его выполняет
PERFORM = {
    "attack": attack.perform,
    "multiattack": multiattack.perform,
    "cast": cast.perform,
    "divine_intervention": cast.perform,
    "natural_recovery": cast.perform,
    "compel": control.perform_compel,
    "order": orders.perform_order,
    "kinesis": telekinesis.perform_kinesis,
    "break_wall": barriers.perform_break,
    "move": move.perform,
    "dash": standard.dash,
    "disengage": standard.disengage,
    "dodge": standard.dodge,
    "hide": stealth.hide,
    "hide_bonus": stealth.hide,
    "help": standard.help_ally,
    "stabilize": standard.stabilize,
    "flee": standard.flee,
    "parley": parley.perform,
    "disarm": disarm.perform,
    "pickup": disarm.pickup,
    "shove": shove.perform,
    "horde_breaker": features.horde_breaker,
    "cleave": fighter.cleave,
    "action_surge": fighter.action_surge,
    "tactical_master": fighter.tactic,
    "steady_aim": rogue.steady_aim,
    "cunning_strike": rogue.cunning_strike,
    "rage": barbarian.start_rage,
    "rage_extend": barbarian.extend_rage,
    "reckless_attack": barbarian.reckless,
    "rage_pounce": barbarian.pounce,
    "brutal_strike": brutal.choose,
    "brutal_follow": brutal.follow,
    "martial_strike": monk.martial_strike,
    "flurry": monk.flurry,
    "patient_defense": monk.patient_defense,
    "step_of_wind": monk.step_of_wind,
    "wholeness_of_body": monk_focus.wholeness,
    "open_hand": monk.open_hand,
    "stunning_strike": monk.choose_stun,
    "bardic_inspiration": bard.inspire,
    "font_of_inspiration": bard.font,
    "innate_sorcery": sorcerer.innate,
    "font_of_magic": sorcerer.font,
    "wild_shape": druid.shape,
    "wild_shape_end": druid.revert,
    "lands_aid": druid.lands_aid,
    "wild_resurgence": druid.resurgence,
    "metamagic": metamagic.choose,
    "offhand_attack": offhand.perform,
    "second_wind": features.second_wind,
    "tireless": features.tireless,
    "use_item": item.use,
    "equip": item.swap,
    "unequip": item.swap,
    "transfer_mark": cast.transfer_mark,
    "channel_divinity": cleric.perform,
    "summon_attack": summons.summon_attack,
    "summon_move": summons.summon_move,
    "escape": standard.escape,
    "breath": breath.perform,
    "area": recharge.perform,
    "smite": paladin.smite,
    "smite_skip": paladin.skip,
    "lay_on_hands": paladin.lay_on_hands,
    "divine_sense": paladin_channel.divine_sense,
    "sacred_weapon": paladin_channel.sacred_weapon,
    "abjure_foes": paladin_channel.abjure_foes,
    "dismissal": dispel_evil.dismissal,
    "break_enchantment": dispel_evil.break_enchantment,
    "find_steed": paladin_channel.find_steed,
    "rebuke_toggle": rebuke.toggle,
    "eldritch_smite": warlock.smite,
    "eldritch_smite_skip": warlock.skip,
    "end_turn": lambda engine, ref, option: [],
}


def ends_now(thing, kind, holder_ref, ref) -> bool:
    # эффект или состояние кончается в этот момент хода ref
    if thing.expires is None or thing.expires.kind != kind:
        return False
    return (thing.expires.owner or holder_ref) == ref


def round_over(thing) -> bool:
    return thing.expires is not None and thing.expires.kind == "rounds" and thing.expires.value <= 0


def survives(thing, kind, holder_ref, ref) -> bool:
    # эффект или состояние остаётся после этого момента хода ref
    if not ends_now(thing, kind, holder_ref, ref):
        return True
    # end_of_turn со value > 0 пропускает столько концов хода владельца (Досада, импровизация)
    if kind == "end_of_turn" and thing.expires.value > 0:
        thing.expires.value -= 1
        return True
    return False


def stand_up(engine, ref) -> None:
    # в начале хода встаёт: лежание не от 0 HP снимается, перемещение хода тратится
    creature = engine.creature(ref)
    if not any(c.id == "prone" and c.source != "0_hp" for c in creature.conditions):
        return
    creature.conditions = [
        c for c in creature.conditions if not (c.id == "prone" and c.source != "0_hp")
    ]
    engine.part(ref).turn.move = 0
    engine.log(f"{engine.name(ref)} встаёт")


def participant_name(state, heroes, ref) -> str:
    if ref in heroes:
        return heroes[ref].name
    name = next(p.name for p in state.participants if p.ref == ref)
    if name == "":
        return ref
    # одинаковые имена различаются номером по порядку участников
    same = [p.ref for p in state.participants if p.name == name and p.ref not in heroes]
    if len(same) > 1:
        return f"{name} {same.index(ref) + 1}"
    return name


class CombatEngine:
    def __init__(self, state, world, heroes, registry, cfg, rng, controllers=None):
        self.held = False
        # конструктор состояние не меняет
        codes = validate_start(state)
        if codes:
            raise CombatSetupError(codes)
        self.state = state
        self.world = world
        self.heroes = heroes
        self.registry = registry
        self.cfg = cfg
        self.rng = rng
        self.modifiers = default_modifier_registry()
        self.modifiers.source("conditions").suppressed = self.aura_quiet
        self.modifiers.register(CoverSource())
        self.modifiers.register(ElevationSource())
        self.modifiers.register(PackTacticsSource())
        self.cast_checks = default_cast_check_registry()
        self.controllers = dict(controllers or {})
        # id главы для «раз за главу» у божественного вмешательства; ставит слой game
        self.chapter_id = ""
        self.scene_id = ""
        for p in state.participants:
            if p.ref in self.controllers:
                continue
            if p.controller == "engine":
                self.controllers[p.ref] = EngineTactics(self)
            if p.controller == "auto_hero":
                self.controllers[p.ref] = AutoHeroController(self)

    # вопросы к состоянию

    @property
    def is_over(self) -> bool:
        return self.state.outcome not in (None, "hero_dying")

    def part(self, ref):
        for p in self.state.participants:
            if p.ref == ref:
                return p
        raise KeyError(ref)

    def is_hero(self, ref) -> bool:
        return ref in self.heroes

    def creature(self, ref) -> CreatureState:
        if ref in self.heroes:
            return self.heroes[ref].creature
        own = self.part(ref).creature
        if own is not None:
            return own
        return self.world.npcs[ref].creature

    def actor(self, ref):
        # для запросов конвейера: лист героя или состояние существа
        if ref in self.heroes:
            return self.heroes[ref]
        return self.creature(ref)

    def monster(self, ref):
        return self.registry.get("monster", self.part(ref).monster_id)

    def monster_of(self, ref) -> bool:
        # у участника есть запись монстра (не герой)
        return not self.is_hero(ref) and self.part(ref).monster_id is not None

    def name(self, ref) -> str:
        return participant_name(self.state, self.heroes, ref)

    def hp_text(self, ref) -> str:
        creature = self.creature(ref)
        return f"HP {hp_label(creature)}"

    def is_capable(self, ref) -> bool:
        return self.part(ref).status == "active" and self.creature(ref).hp_current > 0

    def targetable(self, ref) -> bool:
        # цель атак и заклинаний: боеспособный, лежащий или сдавшийся, не в Эфире (Мерцание)
        return self.part(ref).status in TARGETABLE and not blink.blinked(self, ref)

    def enemy_nearby(self, ref) -> bool:
        # боеспособный враг в зоне участника
        p = self.part(ref)
        for q in self.state.participants:
            if q.side != p.side and q.zone_id == p.zone_id and self.is_capable(q.ref):
                return True
        return False

    def armor_class(self, ref, pierce=False, ignore_magic=False) -> int:
        # pierce -- бронебойная стрела, ignore_magic -- Клинок Северного Ветра
        now_s = self.world.clock.now_s
        if ref in self.heroes:
            return armor_class(self.heroes[ref], self.registry, now_s, pierce, ignore_magic)
        return self.monster_armor_class(ref, pierce, ignore_magic)

    def monster_armor_class(self, ref, pierce, ignore_magic) -> int:
        # число ac статблока; equipment участника/NPC заменяет вклад доспеха и щита статблока
        now_s = self.world.clock.now_s
        monster = self.monster(ref)
        ac = monster.ac
        # в облике зверя (Превращение) снаряжение слито с телом
        worn = None if polymorph.true_form(self, ref) else self.equipment(ref)
        dex = ability_modifier(monster.abilities["dex"])
        if worn is not None:
            ac += gear_ac(self.registry, worn.armor, worn.shield, dex)
            ac -= gear_ac(self.registry, monster.armor, monster.shield, dex)
        if pierce and ac > 12:
            ac = min(ac, 12 + max(dex, 0))
        for effect in live_effects(self.creature(ref), now_s):
            if effect.kind == "ac" and not (ignore_magic and effect.params.get("magic")):
                ac += effect.params["amount"]
        return ac

    def equipment(self, ref):
        # надето на существе: копия у участника (с начала боя), иначе у NPC; None -- по статблоку
        worn = self.part(ref).equipment
        if worn is None and ref in self.world.npcs:
            worn = self.world.npcs[ref].equipment
        return worn

    def tags(self, ref) -> set:
        # теги цели для доп. урона: тип существа, теги монстра и NPC (undead, mor)
        if ref in self.heroes:
            return set()
        result = set()
        if self.part(ref).monster_id is not None:
            # тип существа -- прежний и в облике зверя (Превращение)
            monster = self.registry.get("monster", polymorph.original_id(self, ref))
            result.add(monster.creature_type)
            result.update(monster.tags)
        if ref in self.world.npcs:
            result.update(self.world.npcs[ref].tags)
        return result

    def log(self, text) -> None:
        self.state.log.append(text)

    def record_move(self, ref, from_zone, to_zone) -> None:
        self.state.moves.append(
            MoveRecord(ref=ref, from_zone=from_zone, to_zone=to_zone, log_index=len(self.state.log))
        )
        barriers.moved(self, ref, to_zone)

    def intervene(self, hero):
        # божественное вмешательство (+9) вместо смерти героя; id бога или None
        god_id = divine.try_intervention(
            hero, self.world, self.rng, self.cfg, self.chapter_id, self.scene_id
        )
        if god_id is not None:
            self.log(f"  {hero.name}: {self.world.pantheon[god_id].name} вмешивается и спасает")
        return god_id

    def save(self, ref, ability, dc, cover=0, base_adv="normal"):
        # спасбросок участника (герой с мастерством, монстр -- по модификатору);
        # cover -- бонус укрытия от источника в другой зоне (работает для Ловкости)
        if ref in self.heroes:
            parts = saving_throw_parts(
                self.heroes[ref], self.registry, ability, paladin_aura.combat_bonus(self, ref),
            )
        else:
            score = self.monster(ref).abilities[ability]
            parts = [(ABILITY_SHORT[ability], ability_modifier(score))]
            if aura := paladin_aura.combat_bonus(self, ref):
                parts.append(("аура", aura))
        bonus = sum(value for _, value in parts)
        tags = {}
        if cover:
            tags["cover"] = cover
        request = RollRequest(
            kind="save", actor=self.actor(ref), actor_id=ref, ability=ability, bonus=bonus, dc=dc,
            tags=tags, bonus_parts=parts, base_adv=base_adv,
        )
        result = roll(request, self.rng, self.registry, modifiers=self.modifiers)
        if ref in self.heroes:
            hero = self.heroes[ref]
            result = indomitable.apply(hero, self.registry, self.rng, result)
            result = dark_luck.apply(hero, self.registry, self.rng, result)
        self.log(f"  {self.name(ref)}: спасбросок {ability}: {result.log.text}")
        return result

    def all_creatures(self) -> list:
        return [(p.ref, self.creature(p.ref)) for p in self.state.participants]

    def concentration_targets(self, owner_ref) -> dict:
        # эффекты концентрации владельца: {id заклинания: [имена целей]}
        result = {}
        for ref, creature in self.all_creatures():
            for e in creature.active_effects:
                if e.expires is not None and e.expires.kind == "concentration" \
                        and e.expires.owner == owner_ref:
                    names = result.setdefault(e.id, [])
                    if self.name(ref) not in names:
                        names.append(self.name(ref))
        return result

    def drop_concentration_effects(self, owner_ref) -> None:
        # концентрация владельца кончилась: снимаем его эффекты со всех участников
        banish.recall(self, owner_ref)
        control.release(self, owner_ref)
        conjured.release(self, owner_ref)
        polymorph.release(self, owner_ref)
        for _, creature in self.all_creatures():
            creature.active_effects = [
                e for e in creature.active_effects
                if not (e.expires is not None and e.expires.kind == "concentration"
                        and e.expires.owner == owner_ref)
            ]
            creature.conditions = [
                c for c in creature.conditions
                if not (c.expires is not None and c.expires.kind == "concentration"
                        and c.expires.owner == owner_ref)
            ]

    # истечение эффектов

    def expire(self, kind, ref) -> None:
        # start_of_turn / end_of_turn: снимаем эффекты и состояния, чей хозяин -- ref
        for holder_ref, creature in self.all_creatures():
            creature.active_effects = [
                e for e in creature.active_effects if survives(e, kind, holder_ref, ref)
            ]
            creature.conditions = [
                c for c in creature.conditions if survives(c, kind, holder_ref, ref)
            ]

    def tick_rounds(self) -> None:
        # конец раунда: value уменьшается, при 0 снимается
        for _, creature in self.all_creatures():
            for thing in creature.active_effects + creature.conditions:
                if thing.expires is not None and thing.expires.kind == "rounds":
                    thing.expires.value -= 1
            creature.active_effects = [e for e in creature.active_effects if not round_over(e)]
            creature.conditions = [c for c in creature.conditions if not round_over(c)]

    # бой

    def start(self) -> list[DomainEvent]:
        if self.state.round != 0:
            raise ValueError("бой уже начат")
        # у именованного NPC без состояния оно заводится из записи монстра
        for p in self.state.participants:
            npc = self.world.npcs.get(p.ref)
            if npc is not None and p.creature is None:
                self.give_npc_hp(npc, p.ref)
            if npc is not None and p.equipment is None and npc.equipment is not None:
                p.equipment = npc.equipment.model_copy(deep=True)
        cast.convert_pending_marks(self)
        roles.assign_roles(self)
        initiative.roll_initiative(self)
        monk_auto.metabolism(self)
        self.state.round = 1
        self.state.turn_index = 0
        self.log("Бой начался")
        return []

    def give_npc_hp(self, npc, ref) -> None:
        # без состояния -- HP монстра; заглушка 1/1 от ensure_creature -- тоже (состояния остаются)
        creature = npc.creature
        if creature is not None and (creature.hp_current, creature.hp_max) != (1, 1):
            return
        hit_points = self.monster(ref).hp
        if creature is None:
            npc.creature = CreatureState(hp_current=hit_points, hp_max=hit_points)
        elif hit_points > 1:
            creature.hp_current = creature.hp_max = hit_points

    def available_actions(self, ref) -> list[ActionOption]:
        return list_options(self, ref)

    def finish(self, events) -> list[DomainEvent]:
        # флаги мира по событиям, затем проверка конца боя
        apply_events(self.world, events)
        return events + end.check_end(self)

    def perform(self, ref, option_id) -> list[DomainEvent] | Rejected:
        option = None
        for candidate in self.available_actions(ref):
            if candidate.id == option_id:
                option = candidate
        if option is None:
            return Rejected(reason="not_available", report_tag=None)
        paladin.close_window(self, ref, option.kind)
        warlock.close_window(self, ref, option.kind)
        events = PERFORM[option.kind](self, ref, option)
        return self.finish(events)

    def improvise(
        self, ref, *, skill, category, effect, target=None, zone=None, position="controlled"
    ):
        return improvise.improvise(
            self, ref, skill=skill, category=category, effect=effect, target=target, zone=zone,
            position=position,
        )

    def parley(self, ref, *, skill, outcome, target=None):
        return parley.parley(self, ref, skill, outcome, target)

    def start_turn(self, ref) -> list[DomainEvent]:
        p = self.part(ref)
        p.turn = TurnState()
        # Убийца колоссов: раз в ход, в том числе при атаке по возможности в чужой ход
        for other in self.state.participants:
            other.turn.colossus_used = False
        # Скрытая атака -- раз в ход, в том числе при атаке по возможности в чужой ход
        sneak.reset(self)
        self.state.savage_used = []
        events = self.burn(ref)
        blink.start_turn(self, ref)
        self.expire("start_of_turn", ref)
        life_aura.start_turn(self, ref)
        events += sentries.start_turn(self, ref)
        banish.start_turn(self, ref)
        events += control.start_turn(self, ref)
        asleep = "incapacitated" in {c.id for c in with_implied(self.creature(ref))}
        if p.status == "active" and p.side == "enemies" and self.monster_of(ref) and not asleep:
            stealth.search(self, ref)
        barbarian.check(self, ref)
        druid.check(self, ref)
        if p.status == "active":
            fighter.heroic_warrior(self, ref)
            stand_up(self, ref)
            tempo.start_turn(self, ref)
            recharge.start_turn(self, ref)
            paladin_channel.abjure_turn(self, ref)
            zone_effects.sleet_prone(self, ref)
            return events + move.hazard_check(self, ref)
        return events + downed.death_save(self, ref)

    def log_notes(self, dealt) -> None:
        # сопротивление, уязвимость, иммунитет, временные HP -- когда итог отличается от броска
        for note in dealt.notes:
            self.log(f"  {note}")

    def damage(self, ref, amount, damage_type) -> DamageResult:
        # единственный путь урона в бою: иммунитеты, сопротивления и уязвимости монстра из статблока
        lists = {"resistances": [], "vulnerabilities": [], "immunities": []}
        if self.monster_of(ref):
            monster = self.monster(ref)
            lists = {
                "resistances": monster.damage_resistances,
                "vulnerabilities": monster.damage_vulnerabilities,
                "immunities": monster.damage_immunities,
            }
        lists["immunities"] = lists["immunities"] + zone_effects.extra_immunities(self, ref)
        lists["resistances"] = lists["resistances"] + barbarian.resistances(self, ref)
        lists["resistances"] = lists["resistances"] + life_aura.resistances(self, ref)
        if self.is_hero(ref):
            ward = natural_recovery.ward_resistances(self.heroes[ref], self.registry)
            lists["resistances"] = lists["resistances"] + ward
        # сфера и стена (К9.6а): урон не проходит
        if barriers.shielded(self, ref):
            lists["immunities"] = lists["immunities"] + [damage_type]
        dealt = apply_damage(
            self.actor(ref), amount, damage_type, self.registry,
            now_s=self.world.clock.now_s, **lists,
        )
        # 0 хитов обрывают Дикий облик; 0 временных -- Превращение
        druid.check(self, ref)
        polymorph.check(self, ref)
        if dealt.final > 0:
            control.on_damage(self, ref)
        return dealt

    def impose(self, ref, condition) -> bool:
        # состояние на существо; монстр с иммунитетом к нему его не получает
        reason = self.impose_blocker(ref, condition)
        if reason is not None:
            word = self.registry.get("condition", condition.id).name
            self.log(f"  {self.name(ref)}: {reason}{word}")
            return False
        self.creature(ref).conditions.append(condition)
        return True

    def impose_blocker(self, ref, condition) -> str | None:
        # почему состояние не ложится (начало строки лога до названия состояния) или None
        checks = (
            (lambda: self.monster_of(ref)
             and condition.id in self.monster(ref).condition_immunities,
             "иммунитет к состоянию "),
            (lambda: self.is_hero(ref)
             and natural_recovery.ward_blocks(self.heroes[ref], self.registry, condition.id),
             "Защита природы — не "),
            (lambda: condition.id in barbarian.MINDLESS and barbarian.mindless(self, ref),
             "Безумная ярость — не "),
            (lambda: condition.id in paladin_aura.combat_warded(self, ref),
             "Аура паладина — не "),
            (lambda: magic_blocked(self.creature(ref), condition, self.registry),
             "Свобода перемещения — не "),
            (lambda: condition.id in WARDED and self.warded(ref, condition.source),
             "защита не даёт наложить состояние "),
        )
        return next((reason for check, reason in checks if check()), None)

    def aura_quiet(self, ref) -> set:
        # состояния, которые аура паладина гасит на участнике (не участник боя — ничего)
        if ref not in {p.ref for p in self.state.participants}:
            return set()
        return paladin_aura.combat_warded(self, ref)

    def warded(self, ref, source) -> bool:
        # цель под защитой от существ с тегами источника (Защита от зла и добра)
        if source not in {p.ref for p in self.state.participants}:
            return False
        tags = self.tags(source)
        return any(
            e.kind == "ward" and e.params.get("block", True)
            and tags & set(e.params["tags"].split(","))
            for e in self.creature(ref).active_effects
        )

    def burn(self, ref) -> list[DomainEvent]:
        # зажигательная стрела: в начале хода цели ещё урон огнём (эффект сам снимается далее);
        # опутанная лозами цель получает урон Опутывающего удара
        events = []
        for effect in list(self.creature(ref).active_effects):
            if effect.kind not in ("burning", "ensnared", "burn") or not self.is_capable(ref):
                continue
            label = "Горение"
            if effect.kind != "burning":
                label = self.registry.get("spell", effect.id).name
            dice, bonus = split_dice(effect.params["dice"])
            rolled = roll_damage(
                self, effect.source, dice, bonus, False, label=label,
                damage_type=effect.params["damage_type"],
            )
            dealt = self.damage(ref, rolled.total, effect.params["damage_type"])
            self.log_notes(dealt)
            self.log(f"  {self.name(ref)}: {self.hp_text(ref)}")
            events += downed.after_damage(self, ref, dealt, effect.source)
            paladin.burn_save(self, ref, effect)
        return events

    def run_controller(self, ref) -> list[DomainEvent]:
        events = []
        controller = self.controllers[ref]
        while True:
            options = self.available_actions(ref)
            ids = [o.id for o in options]
            point = DecisionPoint(kind="turn_action", actor=ref, options=ids)
            choice = controller.choose(options, point)
            if choice not in ids and choice != "hold":
                raise ValueError(f"{ref}: вариант {choice!r} недоступен")
            if choice == "end_turn":
                break
            if choice == "hold":
                # один шаг игрока: ход остаётся открытым, меню покажет, что осталось
                self.held = True
                break
            events += self.perform(ref, choice)
            if self.is_over or not self.is_capable(ref):
                break
        return events

    def next_turn(self) -> None:
        # конец хода: повторные спасброски удержанного (Удержание личности, Паутина), Мерцание
        ref = self.state.initiative_order[self.state.turn_index]
        cast_conditions.repeat_saves(self, ref)
        blink.end_turn(self, ref)
        self.state.turn_index += 1
        if self.state.turn_index >= len(self.state.initiative_order):
            self.state.turn_index = 0
            self.tick_rounds()
            self.state.round += 1

    def step(self) -> list[DomainEvent]:
        if self.is_over:
            raise ValueError("бой окончен")
        ref = self.state.initiative_order[self.state.turn_index]
        if self.part(ref).status in ("dead", "fled", "surrendered"):
            self.next_turn()
            return []
        events = []
        if self.state.turn_started_for == ref:
            # ход уже начат (герой очнулся в фазе NPC): start_turn и заголовок не повторяем
            self.state.turn_started_for = None
        else:
            events = [DomainEvent(type="turn_started", data={"round": self.state.round, "id": ref})]
            self.log(f"--- раунд {self.state.round}, ход: {self.name(ref)} ---")
            events += self.start_turn(ref)
            events = self.finish(events)
            if self.is_over:
                return events
        # упавший герой, вставший от спасброска (натуральная 20), действует в этот же ход
        # колеблющийся теряет ход, но эффекты начала хода (горение и т.п.) уже сработали
        if self.is_capable(ref) and not parley.lose_turn(self, ref):
            events += self.run_controller(ref)
            if self.is_over or self.held:
                if not self.is_over:
                    # игрок держит ход: он продолжится со следующего шага
                    self.held = False
                    self.state.turn_started_for = ref
                return events
        barbarian.end_turn(self, ref)
        monk_auto.self_restore(self, ref)
        rogue.end_turn(self, ref)
        druid.check(self, ref)
        # отложенный урон и повторы (Едкая сфера, Смертельный ужас, Заражение), щупальца
        events += self.finish(cast_lasting.end_turn(self, ref) + sentries.end_turn(self, ref))
        self.expire("end_of_turn", ref)
        # конец хода во вражеской ауре (Духовные стражи)
        events += self.finish(aura.tick(self, ref))
        aura.clear_marks(self)
        if self.is_over:
            return events
        self.next_turn()
        return events

    def run_to_end(self, max_rounds=None) -> list[DomainEvent]:
        if max_rounds is None:
            max_rounds = self.cfg.combat.max_rounds
        events = []
        while not self.is_over:
            if self.state.round > max_rounds:
                raise CombatRoundLimit(f"бой не кончился за {max_rounds} раундов")
            events += self.step()
        return events

    def end_combat(self) -> list[DomainEvent]:
        if self.is_over:
            raise ValueError("бой уже окончен")
        self.state.outcome = "ended_by_master"
        return end.conclude(self)
