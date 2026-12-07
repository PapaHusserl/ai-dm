# Му2 (docs/plan-mu2.md, критерий 3): ротация треков темы в SoundController -- каждый вход в тему
# даёт следующий трек по кругу; без смены темы трек не меняется; /music и эмбиент -- по текущему
# треку.
from audio_kit import (
    FakeClock,
    FakePlayer,
    RecordingPrefs,
    audio_config,
    audio_dir,
    index_dict,
    state,
)

from ai_dm.audio.catalog import load_audio
from ai_dm.audio.control import SoundController

TAVERN = {"tags": ("таверна",)}
TRACKS = ["e1.ogg", "e2.ogg", "e3.ogg"]


def rig(tmp_path):
    data = index_dict()
    data["themes"]["explore"] = {"music": TRACKS, "ambient": "wind.ogg"}
    folder = audio_dir(tmp_path, data=data)
    player, clock = FakePlayer(), FakeClock()
    sound = SoundController(
        player, load_audio(folder), audio_config(min_switch_s=0), RecordingPrefs(), now=clock.now
    )
    return sound, player, clock


def music_name(player):
    return player.last_path("music").name


def enter_explore_again(sound, clock):
    clock.advance(1)
    sound.update(state(**TAVERN))
    clock.advance(1)
    sound.update(state())


def test_first_entry_plays_first_track(tmp_path):
    sound, player, _ = rig(tmp_path)
    sound.update(state())
    assert music_name(player) == "e1.ogg"


def test_each_new_entry_plays_next_track_in_a_circle(tmp_path):
    sound, player, clock = rig(tmp_path)
    sound.update(state())
    names = [music_name(player)]
    for _ in range(3):
        enter_explore_again(sound, clock)
        names.append(music_name(player))
    assert names == ["e1.ogg", "e2.ogg", "e3.ogg", "e1.ogg"]


def test_same_theme_again_does_not_change_track(tmp_path):
    sound, player, clock = rig(tmp_path)
    sound.update(state())
    clock.advance(100)
    sound.update(state())
    assert len(player.layer_calls("music")) == 1


def test_other_theme_counts_its_own_entries(tmp_path):
    sound, player, clock = rig(tmp_path)
    sound.update(state(**TAVERN))
    enter_explore_again(sound, clock)
    assert music_name(player) == "e1.ogg"


def test_status_names_current_track(tmp_path):
    sound, _, clock = rig(tmp_path)
    sound.update(state())
    enter_explore_again(sound, clock)
    assert "Тема: explore (e2.ogg + wind.ogg)" in sound.command("")


def test_ambient_on_uses_current_theme_ambient(tmp_path):
    sound, player, clock = rig(tmp_path)
    sound.update(state())
    enter_explore_again(sound, clock)
    sound.command("ambient off")
    sound.command("ambient on")
    assert player.last_path("ambient").name == "wind.ogg"
    assert music_name(player) == "e2.ogg"


def test_music_on_after_off_is_a_new_entry(tmp_path):
    sound, player, _ = rig(tmp_path)
    sound.update(state())
    sound.command("off")
    sound.command("on")
    assert music_name(player) == "e2.ogg"
