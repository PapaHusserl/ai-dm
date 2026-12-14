from typing import Literal

from pydantic import BaseModel, Field

from ai_dm.content.models.common import DAMAGE_TYPE_WORDS
from ai_dm.core.dice import roll_damage_dice, roll_dice
from ai_dm.rules.creatures import D20_KINDS, creature_of, is_hero, live_effects
from ai_dm.rules.derived import feat_effects, hero_feature_ids
from ai_dm.rules.growth import note_roll
from ai_dm.rules.modifiers import default_modifier_registry
from ai_dm.rules.modifiers.species import species_effects
from ai_dm.rules.names import ABILITY_SHORT, SKILL_NAMES
from ai_dm.state.creature import CreatureState
from ai_dm.state.hero import HeroState

KINDS = D20_KINDS + ("damage",)

# виды бросков, на которых тратится вдохновение (атаки -- Ж6)
INSPIRATION_KINDS = ("check", "save", "death_save")
DEATH_SAVE_DC = 10

REROLL_WORDS = {"luck": "удача", "heroic_inspiration": "вдохновение"}

# подписи эффектов и источников без названия в реестре (источник преимущества или помехи)
SOURCE_WORDS = {
    "dodge": "уклонение", "help": "помощь", "divine_favor": "молитва", "divine_curse": "кара",
    "sap": "ослаблен", "vex": "досада", "improvised_advantage": "импровизация",
    "groomed": "ухожен", "steady_aim": "верный прицел",
}

OUTCOME_WORDS = {
    "hit": "попадание",
    "crit": "критическое попадание",
    "miss": "промах",
    "success": "успех",
    "fail": "провал",
}


class RollRequest(BaseModel):
    kind: str
    actor: HeroState | CreatureState
    actor_id: str = ""
    target: HeroState | CreatureState | None = None
    target_id: str | None = None
    ability: str | None = None
    skill: str | None = None
    tags: dict[str, bool | int | str] = Field(default_factory=dict)
    base_adv: Literal["normal", "advantage", "disadvantage"] = "normal"
    # откуда base_adv: «дальность», «враг рядом»; пусто -- не подписывается
    base_adv_label: str = ""
    bonus: int = 0
    # слагаемые бонуса с подписью: («Лов», 4), («мастерство», 2); сумма = bonus
    bonus_parts: list[tuple[str, int]] = Field(default_factory=list)
    # название броска в строке лога: «длинный лук», «Метка охотника»
    label: str = ""
    damage_type: str = ""
    dc: int | None = None
    # пояснение к КД в строке атаки: «бронебойная»
    dc_note: str = ""
    dice: str | None = None
    # игровое время в секундах (для источников «раз в день»)
    now_s: int | None = None


class RollTerm(BaseModel):
    source: str
    value: int
    detail: str = ""
    label: str = ""


class RollLogEntry(BaseModel):
    text: str


class RollResult(BaseModel):
    kind: str
    terms: list[RollTerm]
    total: int
    natural: int | None = None
    d20_rolls: list[int] = Field(default_factory=list)
    advantage: Literal["normal", "advantage", "disadvantage"] = "normal"
    # подписи источников преимущества и помехи (для строки броска)
    advantage_from: list[str] = Field(default_factory=list)
    disadvantage_from: list[str] = Field(default_factory=list)
    dc: int | None = None
    outcome: str | None = None
    rerolls: list[str] = Field(default_factory=list)
    tags: dict[str, bool | int | str] = Field(default_factory=dict)
    log: RollLogEntry


class KeptPair:
    # кости d20 одного броска: одна (обычный) или две (преимущество/помеха)
    def __init__(self, dice, advantage, extra=0, dc=None):
        self.dice = list(dice)
        self.advantage = advantage
        # сумма всего, кроме d20 (бонус и члены источников): для решения о перебросе
        self.extra = extra
        # итоговая СЛ (с dc_bonus) или None: для решения о перебросе
        self.dc = dc
        # все выпавшие грани по порядку (с перебросами)
        self.rolled = list(dice)
        # переброс: (id, выпавшая грань)
        self.steps = []

    @property
    def natural(self) -> int:
        if self.advantage == "advantage":
            return max(self.dice)
        if self.advantage == "disadvantage":
            return min(self.dice)
        return self.dice[0]


def reroll_kept(kept_pair, rng, reroll_id) -> int:
    # заменяет кость, давшую natural (при равенстве -- первую); возвращает новый natural
    index = kept_pair.dice.index(kept_pair.natural)
    face = rng.d(20)
    kept_pair.dice[index] = face
    kept_pair.rolled.append(face)
    kept_pair.steps.append((reroll_id, face))
    return kept_pair.natural


def luck(request, kept_pair, rng, registry) -> str | None:
    # Luck (полурослик): 1 на к20-тесте перебрасывается
    luck_trait = luck_id(request, registry)
    if luck_trait is None or kept_pair.natural != 1:
        return None
    reroll_kept(kept_pair, rng, luck_trait)
    return luck_trait


def best_natural(kept_pair) -> int:
    # лучшее, что может дать переброс: 20; при помехе -- не выше второй кости пары
    if kept_pair.advantage != "disadvantage":
        return 20
    return max(kept_pair.dice)


def inspiration_failed(request, kept_pair) -> bool:
    # провал, который переброс может исправить: СЛ известна, 20 на перебросе спасёт
    dc = DEATH_SAVE_DC if request.kind == "death_save" else kept_pair.dc
    if dc is None:
        return False
    natural = kept_pair.natural
    failed = natural + kept_pair.extra < dc or (request.kind == "death_save" and natural == 1)
    return failed and best_natural(kept_pair) + kept_pair.extra >= dc


def heroic_inspiration(request, kept_pair, rng, registry) -> str | None:
    # героическое вдохновение тратится само на первый провал (решение 1 шага 165)
    actor = request.actor
    if not is_hero(actor) or not actor.heroic_inspiration:
        return None
    if request.kind not in INSPIRATION_KINDS or not inspiration_failed(request, kept_pair):
        return None
    reroll_kept(kept_pair, rng, "heroic_inspiration")
    actor.heroic_inspiration = False
    return "heroic_inspiration"


def spent_lines(result) -> list[str]:
    return ["Вдохновение потрачено"] if "heroic_inspiration" in result.rerolls else []


REROLLERS = [luck, heroic_inspiration]

# Вдохновение барда (К5 Б3): кость на союзнике, прибавляется к проваленному к20 (атака, спасбросок,
# проверка), если может его спасти; тратится вместе с броском
BARDIC = "bardic_inspiration"
BARDIC_KINDS = ("attack", "save", "check")


def bardic_term(request, kept_pair, rng, registry) -> RollTerm | None:
    if request.kind not in BARDIC_KINDS or kept_pair.dc is None:
        return None
    creature = creature_of(request.actor)
    found = [e for e in live_effects(creature, request.now_s) if e.id == BARDIC]
    if not found:
        return None
    natural = kept_pair.natural
    total = natural + kept_pair.extra
    faces = int(found[0].params["die"])
    if total >= kept_pair.dc or total + faces < kept_pair.dc:
        return None
    if request.kind == "attack" and natural in (1, 20):
        return None
    creature.active_effects.remove(found[0])
    face = rng.d(faces)
    label = source_label(registry, BARDIC)
    return RollTerm(source=BARDIC, value=face, detail=f"1d{faces} ({face})", label=label)


def roll(request, rng, registry, *, modifiers=None, rerollers=None) -> RollResult:
    if request.kind not in KINDS:
        raise ValueError(f"неизвестный вид броска: {request.kind!r}")
    if request.kind == "damage":
        return roll_damage_request(request, rng, registry)
    if modifiers is None:
        modifiers = default_modifier_registry()
    if rerollers is None:
        rerollers = REROLLERS
    mods = modifiers.collect(request, registry)
    result = roll_d20(request, rng, registry, mods, rerollers)
    note_roll(request.actor, request)
    return result


def resolve_advantage(request, mods) -> str:
    advantage = request.base_adv == "advantage" or any(m.advantage for m in mods)
    disadvantage = request.base_adv == "disadvantage" or any(m.disadvantage for m in mods)
    if advantage and not disadvantage:
        return "advantage"
    if disadvantage and not advantage:
        return "disadvantage"
    return "normal"


def advantage_labels(request, mods, registry, kind) -> list[str]:
    # подписи источников преимущества (kind="advantage") или помехи без повторов
    result = []
    if request.base_adv == kind and request.base_adv_label:
        result.append(request.base_adv_label)
    for m in mods:
        if not getattr(m, kind):
            continue
        label = m.label or SOURCE_WORDS.get(m.source) or source_label(registry, m.source)
        if label not in result:
            result.append(label)
    return result


def luck_id(request, registry) -> str | None:
    for trait_id, effect in species_effects(request.actor, registry):
        if effect.type == "reroll" and effect.target == "d20_test" and effect.when == "natural_1":
            return trait_id
    return None


def feat_reroll_id(actor, registry, target: str) -> str | None:
    # id черты героя с эффектом-перебросом на данную цель
    if not is_hero(actor):
        return None
    for feat_id in actor.sheet.feats:
        if not registry.has("feat", feat_id):
            continue
        for effect in registry.get("feat", feat_id).effects:
            if effect.type == "reroll" and effect.target == target:
                return feat_id
    return None


def reliable_term(request, natural, registry) -> RollTerm | None:
    # Надёжный талант (плут 7): проверка навыка с владением -- к20 ниже 10 считается 10
    actor = request.actor
    if request.kind != "check" or not request.skill or natural >= 10 or not is_hero(actor):
        return None
    if request.skill not in actor.sheet.skill_proficiencies:
        return None
    if "reliable_talent" not in hero_feature_ids(actor, registry):
        return None
    label = source_label(registry, "reliable_talent")
    detail = f"{natural}→10"
    return RollTerm(source="reliable_talent", value=10 - natural, detail=detail, label=label)


def roll_d20(request, rng, registry, mods, rerollers) -> RollResult:
    advantage = resolve_advantage(request, mods)
    advantage_from = advantage_labels(request, mods, registry, "advantage")
    disadvantage_from = advantage_labels(request, mods, registry, "disadvantage")
    auto_fail = any(m.auto_fail for m in mods)
    dc = request.dc
    if dc is not None:
        dc += sum(m.dc_bonus for m in mods)
    crit_min = min([20] + [m.crit_min for m in mods if m.crit_min is not None])
    kept_pair = None
    natural = None
    extra_terms = []
    rerolls = []
    if not auto_fail:
        count = 1 if advantage == "normal" else 2
        kept_pair = KeptPair([rng.d(20) for _ in range(count)], advantage)
        natural = kept_pair.natural
    # плоские бонусы и кубики источников (кубики после d20)
    for m in mods:
        if m.flat != 0:
            label = source_label(registry, m.source)
            detail = str(abs(m.flat))
            extra_terms.append(RollTerm(source=m.source, value=m.flat, detail=detail, label=label))
        if m.dice is not None and not auto_fail:
            dice_roll = roll_dice(m.dice, rng)
            detail = f"{dice_roll.expr} ({dice_roll.total})"
            label = source_label(registry, m.source)
            sign = -1 if m.penalty else 1
            extra_terms.append(
                RollTerm(source=m.source, value=sign * dice_roll.total, detail=detail, label=label)
            )
    if kept_pair is not None and request.kind in D20_KINDS:
        kept_pair.extra = request.bonus + sum(t.value for t in extra_terms)
        kept_pair.dc = dc
        for reroller in rerollers:
            reroll_id = reroller(request, kept_pair, rng, registry)
            if reroll_id is not None:
                rerolls.append(reroll_id)
        natural = kept_pair.natural
        talent = reliable_term(request, natural, registry)
        if talent is not None:
            kept_pair.extra += talent.value
            extra_terms.append(talent)
        extra_terms += [t for t in [bardic_term(request, kept_pair, rng, registry)] if t]
    d20_rolls = []
    if kept_pair is not None:
        d20_rolls = kept_pair.rolled
    terms = []
    if natural is not None:
        terms.append(RollTerm(source="d20", value=natural))
    terms += bonus_terms(request)
    terms += extra_terms
    total = sum(t.value for t in terms)
    outcome = d20_outcome(request, dc, natural, total, auto_fail, mods, crit_min)
    # снимаем использованные эффекты (Sap, Vex) у бросающего и у цели
    holders = [creature_of(request.actor)]
    if request.target is not None:
        holders.append(creature_of(request.target))
    for creature in holders:
        for m in mods:
            if m.consumes is not None:
                creature.active_effects[:] = [
                    e for e in creature.active_effects if e is not m.consumes
                ]
    steps = []
    first_dice = None
    if kept_pair is not None:
        steps = kept_pair.steps
        first_dice = kept_pair.rolled[:len(kept_pair.dice)]
    return RollResult(
        kind=request.kind,
        terms=terms,
        total=total,
        natural=natural,
        d20_rolls=d20_rolls,
        advantage=advantage,
        advantage_from=advantage_from,
        disadvantage_from=disadvantage_from,
        dc=dc,
        outcome=outcome,
        rerolls=rerolls,
        tags=dict(request.tags),
        log=RollLogEntry(
            text=d20_log(
                request, dc, terms, first_dice, steps, natural, total, outcome,
                advantage_from, disadvantage_from,
            )
        ),
    )


def source_label(registry, source) -> str:
    # подпись слагаемого от источника-модификатора: название заклинания/умения/черты, слово из
    # SOURCE_WORDS или сам id
    for kind in ("spell", "feature", "feat"):
        if registry.has(kind, source):
            return registry.get(kind, source).name
    return SOURCE_WORDS.get(source, source)


def bonus_terms(request) -> list[RollTerm]:
    # бонус запроса по слагаемым; нулевые не печатаются; без раскладки -- одним слагаемым
    parts = request.bonus_parts
    if not parts and request.bonus != 0:
        label = ""
        if request.kind == "attack":
            label = "бонус атаки"
        parts = [(label, request.bonus)]
    return [
        RollTerm(source="bonus", value=value, detail=str(abs(value)), label=label)
        for label, value in parts if value != 0
    ]


def d20_outcome(request, dc, natural, total, auto_fail, mods, crit_min) -> str | None:
    if dc is None:
        return None
    if request.kind == "attack":
        if auto_fail or natural == 1:
            return "miss"
        if natural >= crit_min:
            return "crit"
        if total < dc:
            return "miss"
        if any(m.auto_crit for m in mods):
            return "crit"
        return "hit"
    if auto_fail:
        return "fail"
    if total >= dc:
        return "success"
    return "fail"


POSITION_WORDS = {"controlled": "спокойно", "risky": "рискованно", "desperate": "отчаянно"}


def roll_title(request) -> str:
    # что именно бросается: «Выживание (Мдр), рискованно», «Проверка Сил», «Спасбросок Тел»
    short = ABILITY_SHORT.get(request.ability or "", "")
    word = POSITION_WORDS.get(request.tags.get("position"), "")
    suffix = f", {word}" if word else ""
    if request.kind == "check":
        if request.skill:
            name = SKILL_NAMES.get(request.skill, request.skill)
            return (f"{name} ({short})" if short else name) + suffix
        return (f"Проверка {short}" if short else "Проверка") + suffix
    if request.kind == "save":
        return f"Спасбросок {short}".strip() + suffix
    if request.kind == "attack" and request.label:
        return f"Атака ({request.label})"
    # инициатива и прочее в бою подписываются строкой лога боя
    return ""


def advantage_text(advantage_from, disadvantage_from) -> str:
    # «преим.: высота, скрытно» / «помеха: ниже цели» / гашение «(высота / яд)»
    if advantage_from and disadvantage_from:
        both = " / ".join(advantage_from + disadvantage_from)
        return f"преимущество и помеха гасят друг друга ({both})"
    if advantage_from:
        return "преим.: " + ", ".join(advantage_from)
    if disadvantage_from:
        return "помеха: " + ", ".join(disadvantage_from)
    return ""


def d20_log(
    request, dc, terms, first_dice, steps, natural, total, outcome,
    advantage_from=None, disadvantage_from=None,
) -> str:
    title = roll_title(request)
    prefix = f"{title}: " if title else ""
    if natural is None:
        text = "автопровал"
    else:
        shown = ", ".join(str(n) for n in first_dice)
        for reroll_id, face in steps:
            shown += f" → {REROLL_WORDS.get(reroll_id, reroll_id)} {face}"
        if len(first_dice) > 1:
            shown += f" → {natural}"
        note = advantage_text(advantage_from or [], disadvantage_from or [])
        if note and len(first_dice) > 1:
            shown += f", {note}"
        elif note:
            # преимущество и помеха погасили друг друга: кость одна
            shown += f"; {note}"
        text = f"d20 ({shown})"
        for term in terms:
            if term.source == "d20":
                continue
            sign = "-" if term.value < 0 else "+"
            text += f" {sign} {term.detail}"
            if term.label:
                text += f" {term.label}"
        text += f" = {total}"
    if outcome is not None:
        label = "КД" if request.kind == "attack" else "СЛ"
        note = ""
        if request.dc_note:
            note = f" ({request.dc_note})"
        text += f" против {label} {dc}{note} → {OUTCOME_WORDS[outcome]}"
    return prefix + text


def face_text(rolled, floor=None) -> str:
    # выпавшие числа; поднятые до пола кости -- «1→3»
    return ", ".join(f"{n}→{floor}" if floor and n < floor else str(n) for n in rolled.rolls)


def damage_log_text(
    rolled, bonus, crit, other=None, tag=None, parts=None, label="", damage_type="", floor=None
) -> str:
    # Урон (длинный лук): 1d8 (5) + 4 Лов = 9 колющий; Метка охотника: 1d6 (3) силовой;
    # Savage: Урон: 1d8 (2 | 6 → 6) + 3 = 9 [savage_attacker]; пол кости: 2d6 (1→3, 2→3) + 3 = 9
    faces = face_text(rolled, floor)
    total = rolled.total
    if other is not None:
        other_faces = face_text(other, floor)
        chosen = rolled if rolled.total >= other.total else other
        total = chosen.total
        chosen_faces = face_text(chosen, floor)
        faces = f"{faces} | {other_faces} → {chosen_faces}"
    if not parts and bonus != 0:
        parts = [("", bonus)]
    text = f"{rolled.expr} ({faces})"
    shown = 0
    for part_label, value in parts or []:
        if value == 0:
            continue
        shown += 1
        sign = "-" if value < 0 else "+"
        text += f" {sign} {abs(value)}"
        if part_label:
            text += f" {part_label}"
    if shown > 0 or other is not None or len(rolled.rolls) > 1:
        text += f" = {total}"
    text = f"{label}: {text}" if label else f"Урон: {text}"
    if damage_type:
        text += f" {DAMAGE_TYPE_WORDS.get(damage_type, damage_type)}"
    if crit:
        text += " (крит, кубики ×2)"
    if tag is not None:
        text += f" [{tag}]"
    return text


def weapon_floor(request, registry) -> int | None:
    # Бой двуручным оружием: меньше этого число на кости оружия не выпадает
    if not request.tags.get("two_handed") or not is_hero(request.actor):
        return None
    for effect in feat_effects(request.actor, registry, "weapon_damage"):
        if effect.when == "two_handed" and effect.mode == "floor":
            return effect.value
    return None


def raise_to_floor(rolled, floor):
    # итог с учётом пола кости; сами выпавшие числа остаются как были (для строки «1→3»)
    if floor is None:
        return rolled
    gain = sum(floor - n for n in rolled.rolls if n < floor)
    return rolled.model_copy(update={"total": rolled.total + gain})


def roll_damage_request(request, rng, registry) -> RollResult:
    if request.dice is None:
        raise ValueError("для броска урона нужен dice")
    crit = bool(request.tags.get("crit", False))
    floor = weapon_floor(request, registry)
    rolled = raise_to_floor(roll_damage_dice(request.dice, request.bonus, rng, crit=crit), floor)
    rerolls = []
    other = None
    tag = None
    # Savage Attacker: кубики оружия бросаются дважды, берётся больший набор.
    # Флаг tags["savage_attacker_used"] («раз в ход») ставит вызывающий по result.rerolls.
    feat_id = feat_reroll_id(request.actor, registry, "weapon_damage")
    if (
        feat_id is not None
        and request.tags.get("weapon")
        and not request.tags.get("savage_attacker_used")
    ):
        other = raise_to_floor(roll_damage_dice(request.dice, request.bonus, rng, crit=crit), floor)
        rerolls.append(feat_id)
        tag = feat_id
    elif request.tags.get("empowered"):
        # Усиленное заклинание (адаптация): кости урона бросаются дважды, берётся больший набор
        other = roll_damage_dice(request.dice, request.bonus, rng, crit=crit)
        tag = "empowered_spell"
    total = rolled.total
    if other is not None and other.total > total:
        total = other.total
    terms = [
        RollTerm(source="dice", value=total - request.bonus),
        RollTerm(source="bonus", value=request.bonus),
    ]
    text = damage_log_text(
        rolled, request.bonus, crit, other, tag and source_label(registry, tag),
        request.bonus_parts, request.label, request.damage_type, floor,
    )
    return RollResult(
        kind="damage",
        terms=terms,
        total=total,
        rerolls=rerolls,
        tags=dict(request.tags),
        log=RollLogEntry(text=text),
    )
