from typing import Protocol

from ai_dm.combat import auto_cleric, minions
from ai_dm.combat.zones import distance, drop_steps
from ai_dm.state.combat import DecisionPoint

# атакующие заклинания авто-героя по приоритету; цель -- слабейший враг
ATTACK_SPELLS = (
    "magic_missile", "guiding_bolt", "scorching_ray", "sacred_flame", "fire_bolt", "eldritch_blast",
)
# метамагия авто-героя перед атакующим заклинанием (К5 О2): первый известный по порядку
METAMAGIC_ORDER = ("empowered_spell", "seeking_spell", "heightened_spell", "distant_spell")


class Controller(Protocol):
    def choose(self, options, ctx: DecisionPoint) -> str: ...


class ScriptedController:
    def __init__(self, script):
        self.script = list(script)
        # все полученные DecisionPoint
        self.seen = []

    def choose(self, options, ctx: DecisionPoint) -> str:
        self.seen.append(ctx)
        if not self.script:
            if ctx.kind == "turn_action":
                return "end_turn"
            return "keep"
        choice = self.script.pop(0)
        if choice not in ctx.options:
            raise ValueError(f"нет такого варианта: {choice!r}")
        return choice

    def react(self, ctx: DecisionPoint) -> str:
        # реакция в чужой ход: вариант из сценария, если он стоит первым, иначе -- «да»
        self.seen.append(ctx)
        if self.script and self.script[0] in ctx.options:
            return self.script.pop(0)
        return ctx.options[0]


def is_quarreling(engine, ref) -> bool:
    return any(e.id == "quarreling" for e in engine.creature(ref).active_effects)


def quarrel_targets(engine, ref) -> list[str]:
    # цели поссорившегося: боеспособные союзники по группе, а если их нет -- своей стороны
    me = engine.part(ref)
    mates = [
        p.ref for p in engine.state.participants
        if p.ref != ref and p.side == me.side and engine.is_capable(p.ref)
    ]
    group = [r for r in mates if engine.part(r).group_id == me.group_id]
    return group or mates


class EngineTactics:
    # детерминированная тактика рядовых участников, броски не использует
    def __init__(self, engine):
        self.engine = engine

    def choose(self, options, ctx: DecisionPoint) -> str:
        if ctx.kind == "intent_reconsider":
            return "keep"
        return self.choose_turn(options, ctx.actor)

    def choose_turn(self, options, ref) -> str:
        ids = [o.id for o in options]
        # поссорившийся бьёт своих: ни особых действий, ни толчка
        if not is_quarreling(self.engine, ref):
            chosen = self.pick_early(options, ref)
            if chosen is not None:
                return chosen
        # Коготь упыря, пока цель не парализована (К10.8) -- раньше мультиатаки
        from ai_dm.combat.actions import rider_pick

        rider = rider_pick.pick(self.engine, options, ref)
        if rider is not None:
            return rider
        if "multiattack" in ids:
            return "multiattack"
        attack = self.pick_attack(options, ref)
        if attack is not None:
            return attack
        return self.approach(options, ref)

    def approach(self, options, ref) -> str:
        ids = [o.id for o in options]
        target = self.nearest_enemy(ref)
        if target is None:
            return "end_turn"
        steps = distance(self.engine.state.zones, self.zone(ref), self.zone(target))
        if steps >= 2 and "dash" in ids:
            return "dash"
        if steps >= 1:
            step = self.step_towards(options, target)
            if step is not None:
                return step
        return "end_turn"

    def pick_early(self, options, ref):
        # что делается раньше атаки: особое, толчок вниз, шаг к своему оружию
        for pick in (
            self.pick_order, self.pick_help, self.pick_special, self.pick_shove,
            self.step_to_weapon,
        ):
            chosen = pick(options, ref)
            if chosen is not None:
                return chosen
        return None

    def pick_order(self, options, ref):
        # подчинённый (Подчинение, К9.6а) выполняет приказ героя
        from ai_dm.combat.actions.orders import pick_order

        return pick_order(self.engine, options, ref)

    def pick_help(self, options, ref):
        return minions.pick_help(self.engine, options, ref)

    def pick_special(self, options, ref):
        # опутанный первым делом вырывается: атаковать с помехой и стоять на месте хуже;
        # обезоруженный монстр подбирает своё оружие, монстр с тегом disarmer обезоруживает
        kinds = ["escape"]
        if not self.engine.is_hero(ref):
            kinds += ["pickup", "disarm"]
        for kind in kinds:
            for option in options:
                if option.kind == kind:
                    return option.id
        # заряженное дыхание или паутина (К10.7) -- раньше мультиатаки
        from ai_dm.combat.actions.area_pick import pick

        return pick(self.engine, options, ref)

    def pick_shove(self, options, ref):
        # монстр сталкивает цель в зону ниже (большая разница высот лучше), раз за бой,
        # если группа убивает или гонит прочь; вровень и вверх не толкает
        group = self.engine.state.groups[self.engine.part(ref).group_id]
        flags = self.engine.creature(ref).active_effects
        if group.intent not in ("kill", "drive_off") or any(e.id == "shove_used" for e in flags):
            return None
        zones = self.engine.state.zones
        best, best_drop = None, 0
        for option in options:
            if option.kind != "shove":
                continue
            target_zone = self.zone(option.params["target"])
            drop = drop_steps(zones, target_zone, option.params["zone"])
            if drop > best_drop:
                best, best_drop = option.id, drop
        return best

    def step_to_weapon(self, options, ref):
        # своё выбитое оружие лежит в соседней зоне, а бить в своей некого: идём к нему
        # локальные импорты: цикл импортов
        from ai_dm.combat import disarm
        from ai_dm.combat.actions.attack import lost_weapons

        engine = self.engine
        if engine.is_hero(ref) or not lost_weapons(engine, ref)[1]:
            return None
        if [t for t in self.enemies(ref, "active") if self.zone(t) == self.zone(ref)]:
            return None
        moves = {o.params["zone"]: o.id for o in options if o.kind == "move"}
        for item in engine.state.ground_items:
            if item.owner_ref != ref or item.zone_id not in moves:
                continue
            if disarm.can_pick(engine, ref, item):
                return moves[item.zone_id]
        return None

    def zone(self, ref):
        return self.engine.part(ref).zone_id

    def uses_kill(self, ref) -> bool:
        group = self.engine.state.groups[self.engine.part(ref).group_id]
        return group.intent == "kill"

    def enemies(self, ref, status) -> list:
        # враги стороны: боеспособные ("active") или лежащие ("down")
        engine = self.engine
        if is_quarreling(engine, ref):
            return [] if status == "down" else quarrel_targets(engine, ref)
        side = engine.part(ref).side
        result = []
        for p in engine.state.participants:
            if p.side == side:
                continue
            if status == "active" and engine.is_capable(p.ref) and engine.targetable(p.ref):
                result.append(p.ref)
            if status == "down" and p.status == "down":
                result.append(p.ref)
        return result

    def weakest(self, refs) -> str:
        # наименьшее hp, ничья -- меньший id
        engine = self.engine
        return sorted(refs, key=lambda r: (engine.creature(r).hp_current, r))[0]

    def pick_attack(self, options, ref):
        # импровизированное оружие рядовые участники не берут: подручное вместо шага не бросают;
        # своё оружие авто-герой тоже не бросает
        attacks = [
            o for o in options if o.kind == "attack" and not o.params["nonlethal"]
            and not o.params["weapon"].startswith("improvised")
            and not o.params["weapon"].endswith("_thrown")
        ]
        own_zone = [t for t in self.enemies(ref, "active") if self.zone(t) == self.zone(ref)]
        if not own_zone and self.uses_kill(ref):
            own_zone = [t for t in self.enemies(ref, "down") if self.zone(t) == self.zone(ref)]
        # враг рядом: ближняя атака, а если её нет -- дальняя
        for mode in ("melee", "ranged"):
            near = [t for t in own_zone if self.has_attack(attacks, t, mode)]
            if near:
                return self.first_attack(attacks, self.weakest(near), mode)
        # врага рядом нет: стреляем по самому слабому боеспособному, при kill -- и по лежащему
        far = [t for t in self.enemies(ref, "active") if self.has_attack(attacks, t, "ranged")]
        if not far and self.uses_kill(ref):
            far = [t for t in self.enemies(ref, "down") if self.has_attack(attacks, t, "ranged")]
        if far:
            return self.first_attack(attacks, self.weakest(far), "ranged")
        return None

    def has_attack(self, attacks, target, mode) -> bool:
        return self.first_attack(attacks, target, mode) is not None

    def first_attack(self, attacks, target, mode):
        for option in attacks:
            if option.params["target"] == target and option.params["mode"] == mode:
                return option.id
        return None

    def nearest_enemy(self, ref):
        targets = self.enemies(ref, "active")
        if not targets and self.uses_kill(ref):
            targets = self.enemies(ref, "down")
        if not targets:
            return None
        zones = self.engine.state.zones
        return sorted(targets, key=lambda t: (distance(zones, self.zone(ref), self.zone(t)), t))[0]

    def step_towards(self, options, target):
        # соседняя зона с наименьшим расстоянием до цели (при равенстве -- первая в списке)
        zones = self.engine.state.zones
        moves = [o for o in options if o.kind == "move"]
        if not moves:
            return None
        best = sorted(moves, key=lambda o: distance(zones, o.params["zone"], self.zone(target)))[0]
        return best.id


class AutoHeroController(EngineTactics):
    # тактика + то, что делает сам герой без игрока
    def choose_turn(self, options, ref) -> str:
        # локальный импорт: paladin -> attack -> controllers
        from ai_dm.combat.actions import paladin, warlock

        chosen = (
            paladin.auto_pick(self.engine, options, ref)
            or warlock.auto_pick(self.engine, options, ref) or self.pick_own(options, ref)
        )
        if chosen is not None:
            return chosen
        bless = auto_cleric.pick_bless(self.engine, ref, options)
        if bless is not None:
            return bless
        spell = self.pick_spell(options)
        if spell is not None:
            return spell
        chosen = super().choose_turn(options, ref)
        # Всплеск действий: когда делать больше нечего, а враги ещё есть
        if chosen == "end_turn" and self.enemies(ref, "active"):
            surge = [o.id for o in options if o.kind == "action_surge"]
            return surge[0] if surge else chosen
        return chosen

    def pick_own(self, options, ref):
        # что герой делает сам раньше заклинаний и атаки: лечение, прицел, стабилизация, подбор;
        # лечение союзника (заклинание или Искра) -- после Верного прицела
        ids = [o.id for o in options]
        creature = self.engine.creature(ref)
        if creature.hp_current <= creature.hp_max // 2 and "second_wind" in ids:
            return "second_wind"
        # Ярость -- сразу, пока есть враги (обычно в первом ходу); продлевается атаками
        if "rage" in ids and self.enemies(ref, "active"):
            return "rage"
        monk_choice = (
            self.pick_monk(options, ref) or self.pick_caster(options, ref)
            or self.pick_druid(options, ref)
        )
        if monk_choice is not None:
            return monk_choice
        # Верный прицел перед атакой по врагу в своей зоне (ходить после него нельзя)
        if "steady_aim" in ids and self.enemy_here(ref):
            return "steady_aim"
        return self.pick_support(options, ref)

    def pick_monk(self, options, ref):
        # монах: первый эффект Открытой ладони и Ошеломляющий удар, пока враг рядом; после атак
        # хода -- Шквал ударов (есть фокус), иначе безоружный удар Боевых искусств по слабейшему
        if not self.enemy_here(ref):
            return None
        for kind in ("open_hand", "stunning_strike"):
            chosen = [o.id for o in options if o.kind == kind]
            if chosen:
                return chosen[0]
        if any(o.kind == "attack" for o in options):
            return None
        for kind in ("flurry", "martial_strike"):
            strikes = {o.params["target"]: o.id for o in options if o.kind == kind}
            if strikes:
                return strikes[self.weakest(list(strikes))]
        return None

    def pick_caster(self, options, ref):
        # бард: Вдохновение первому союзнику, пока есть враги; чародей: метамагия перед
        # атакующим заклинанием -- первый известный вариант из METAMAGIC_ORDER
        if not self.enemies(ref, "active"):
            return None
        inspire = [o.id for o in options if o.kind == "bardic_inspiration"]
        if inspire:
            return inspire[0]
        if self.pick_spell(options) is None:
            return None
        chosen = {o.params["option"]: o.id for o in options if o.kind == "metamagic"}
        for option_id in METAMAGIC_ORDER:
            if option_id in chosen:
                return chosen[option_id]
        return None

    def pick_druid(self, options, ref):
        # друид: Помощь земли в зону с двумя и больше врагами; иначе Дикий облик -- самый крепкий
        # зверь из известных (больше хитов статблока)
        zones = [self.zone(t) for t in self.enemies(ref, "active")]
        crowded = [
            o.id for o in options if o.kind == "lands_aid" and zones.count(o.params["zone"]) >= 2
        ]
        if crowded:
            return crowded[0]
        shapes = [o for o in options if o.kind == "wild_shape"]
        if not shapes or not zones:
            return None
        registry = self.engine.registry
        return max(shapes, key=lambda o: registry.get("monster", o.params["form"]).hp).id

    def pick_support(self, options, ref):
        # лечение союзника, стабилизация, Истребитель орд, подбор оружия
        healing = auto_cleric.pick_heal(self.engine, ref, options)
        if healing is not None:
            return healing
        for option in options:
            if option.kind in ("stabilize", "horde_breaker"):
                return option.id
        if self.engine.heroes[ref].equipped.main_hand is None:
            for option in options:
                if option.kind == "pickup":
                    return option.id
        return None

    def enemy_here(self, ref) -> bool:
        return any(self.zone(t) == self.zone(ref) for t in self.enemies(ref, "active"))

    def pick_spell(self, options):
        for spell_id in ATTACK_SPELLS:
            casts = [o for o in options if o.kind == "cast" and o.params["spell"] == spell_id]
            if casts:
                target = self.weakest([o.params["target"] for o in casts])
                return [o.id for o in casts if o.params["target"] == target][0]
        return None
