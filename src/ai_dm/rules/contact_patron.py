from ai_dm.rules.derived import hero_feature_ids

# Связь с покровителем (колдун 9, К9.12): «Связь с иным планом» всегда подготовлена; раз до
# длинного отдыха -- без ячейки, спасбросок заклинания успешен сам. Только вне боя (1 минута).
FEATURE = "contact_patron"
POOL = FEATURE
SPELL = "contact_other_plane"
LABEL = "Связь с покровителем"


def problem(hero, spell, circle, registry):
    # почему каст без ячейки невозможен: (код, сообщение) или None
    if FEATURE not in hero_feature_ids(hero, registry):
        return ("no_feature", f"у {hero.name} нет Связи с покровителем")
    pool = hero.creature.resources.get(POOL)
    if pool is None or pool.current <= 0:
        return ("no_contact_patron", f"{LABEL} уже была — до длинного отдыха")
    if spell.id != SPELL:
        return ("bad_spell", f"{spell.name}: {LABEL} — только «Связь с иным планом»")
    if circle != spell.level:
        return ("bad_circle", f"{spell.name}: {LABEL} — только кругом {spell.level}")
    return None


def spend(hero) -> None:
    hero.creature.resources[POOL].current -= 1
