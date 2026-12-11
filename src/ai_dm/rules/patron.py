# Покровитель колдуна -- NPC мира (К6, решение 3): заводится, когда в мире появляется герой-колдун,
# вид и облик уточняются с подклассом (Исчадие на 3 уровне). Связь герой -> NPC -- тег
# "patron_of:<id героя>" у NPC; схема сейва не меняется. NPC вне карты (location_id нет), не
# именованный: случайная смерть мира его не берёт.
from ai_dm.core.rng import Rng
from ai_dm.state.world import NPC

PATRON_CLASS = "warlock"
PATRON_TAG = "patron"
# имена покровителя; выбор -- ГСЧ мира при заведении
PATRON_NAMES = (
    "Азгарот", "Белиара", "Ваалзефон", "Кзаротх", "Мефрис", "Шаэлимос", "Оргрет", "Сериваль",
)
# подкласс -> (вид, облик); None -- подкласса ещё нет (SRD: «голос в тенях, личность неясна»)
PATRON_KINDS = {
    None: ("неведомый покровитель", "голос в тенях; кто он и каков с виду — колдун пока не знает"),
    "fiend_patron": (
        "исчадие",
        "исчадие Нижних планов — демон или дьявол; является в дыму и жаре, глаза тлеют углями",
    ),
}
# отношение к герою при заведении: договор заключён, покровитель доволен слугой
PATRON_ATTITUDE = 25


def patron_tag(hero) -> str:
    return f"patron_of:{hero.id}"


def patron_of(world, hero) -> NPC | None:
    # NPC-покровитель героя или None
    tag = patron_tag(hero)
    for npc in world.npcs.values():
        if tag in npc.tags:
            return npc
    return None


def patron_kind(hero) -> tuple[str, str]:
    # (вид, облик) по подклассу героя; неизвестный подкласс -- как без подкласса
    return PATRON_KINDS.get(hero.sheet.subclass_of(PATRON_CLASS), PATRON_KINDS[None])


def player_patron(hero) -> tuple[str, str]:
    # имя и облик покровителя от игрока (решение 5): feature_choices["patron"] = [имя, облик];
    # пустое -- придумывает движок
    given = list(hero.sheet.feature_choices.get("patron", [])) + ["", ""]
    return given[0].strip(), given[1].strip()


def patron_look(hero) -> tuple[str, str]:
    # (вид, облик): облик игрока важнее облика по подклассу
    kind, look = patron_kind(hero)
    return kind, player_patron(hero)[1] or look


def ensure_patron(world, hero) -> NPC | None:
    # заводит покровителя колдуну без него и обновляет вид по подклассу; не колдун -- None
    if not hero.sheet.has_class(PATRON_CLASS):
        return None
    kind, look = patron_look(hero)
    npc = patron_of(world, hero)
    if npc is None:
        name = player_patron(hero)[0]
        if not name:
            rng = Rng.from_state(world.rng)
            name = PATRON_NAMES[rng.randbelow(len(PATRON_NAMES))]
            world.rng = rng.state
        npc = NPC(
            id=f"patron_{hero.id}", name=name, origin="engine", known_name=name,
            motive="держит колдуна договором и ждёт от него служения",
            means=["сила, данная колдуну по договору"], attitude=PATRON_ATTITUDE,
            tags=[PATRON_TAG, patron_tag(hero)],
        )
        world.npcs[npc.id] = npc
    npc.notes = f"Покровитель колдуна {hero.name} ({kind}). Облик: {look}."
    return npc


def patron_data(world, hero) -> dict | None:
    # покровитель для листа и рассказчика: id, имя, вид, облик, отношение
    npc = patron_of(world, hero)
    if npc is None:
        return None
    kind, look = patron_look(hero)
    return {
        "id": npc.id, "name": npc.name, "kind": kind, "appearance": look,
        "attitude": npc.attitude, "status": npc.status,
    }
