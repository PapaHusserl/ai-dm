# Шаг 266, П1: запись таблицы осложнений (docs/plan-266.md, «Тесты» П1, «Запись пака»;
# «Решения» п. 13, 22, 23).
# Ожидаемый API: ai_dm.content.models.complications.Complication(text, effect=None,
#   damage_type=None) -- effect из "time" / "damage" / "alert"; damage_type обязателен при
#   effect "damage" и запрещён без него; Location.complications: list[Complication] читает
#   локацию пака (строка вместо объекта -- ошибка).
import pytest
from pydantic import ValidationError

from ai_dm.state.world import Location


def complication(**fields):
    from ai_dm.content.models.complications import Complication

    return Complication(**fields)


def location(entries):
    return Location.model_validate({"id": "crypt", "name": "Крипта", "complications": entries})


def test_text_only_record_has_no_effect():
    entry = complication(text="Плита уходит из-под ног")
    assert entry.effect is None
    assert entry.damage_type is None


def test_time_effect_is_accepted():
    assert complication(text="Обвал", effect="time").effect == "time"


def test_alert_effect_is_accepted():
    assert complication(text="Шум", effect="alert").effect == "alert"


def test_damage_effect_with_type_is_accepted():
    entry = complication(text="Газ", effect="damage", damage_type="poison")
    assert entry.damage_type == "poison"


def test_unknown_effect_is_refused():
    with pytest.raises(ValidationError):
        complication(text="Проклятие", effect="curse")


def test_damage_without_type_is_refused():
    with pytest.raises(ValidationError):
        complication(text="Газ", effect="damage")


def test_damage_type_without_damage_effect_is_refused():
    with pytest.raises(ValidationError):
        complication(text="Газ", damage_type="poison")


def test_damage_type_with_time_effect_is_refused():
    with pytest.raises(ValidationError):
        complication(text="Газ", effect="time", damage_type="poison")


def test_unknown_field_is_refused():
    with pytest.raises(ValidationError):
        complication(text="Газ", power=3)


def test_text_is_required():
    with pytest.raises(ValidationError):
        complication(effect="time")


def test_location_loads_pack_record_with_effect():
    place = location([{"text": "Плита уходит из-под ног", "effect": "time"}])
    assert place.complications[0].effect == "time"


def test_location_refuses_a_string_instead_of_an_object():
    with pytest.raises(ValidationError):
        location(["Плита уходит из-под ног"])


def test_location_refuses_unknown_effect_in_pack_record():
    with pytest.raises(ValidationError):
        location([{"text": "Плита", "effect": "curse"}])


def test_location_complications_default_to_empty():
    assert Location(id="crypt", name="Крипта").complications == []
    assert Location(id="crypt", name="Крипта").tension is None
