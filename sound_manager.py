import os

import pygame


MUSIC_VOLUME = 0.25
SFX_VOLUME = 0.6

SOUND_FILES = {
    "button_hover": ["button_hover.mp3"],
    "button_click": ["button_click.mp3", "buttom_click.mp3"],
    "piece_pick": ["piece_pick.mp3"],
    "wrong_place": ["wrong_place.mp3"],
    "correct_place": ["correct_place.mp3"],
    "locked_piece": ["locked_piece.mp3", "locked_piace.mp3"],
    "round_complete": ["round_complete.mp3"],
    "next_round": ["next_round.mp3"],
    "game_complete": ["game_complete.mp3"],
    "tick_tock": ["tick_tock.mp3"],
    "tension_loop": ["tension_loop.mp3", "trnsion_loop.mp3"],
    "time_deep": ["time_deep.mp3"],
    "time_up": ["time_up.mp3"],
}

_sounds = {}
_loaded = False
_last_played = {}
_music_loaded = False
_timer_last_second = None
_timer_time_up_played = False
_tension_channel = None


def _sound_dirs():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    return [
        os.path.join(base_dir, "assets", "sounds"),
        os.path.join(base_dir, "asaets", "sounds"),
    ]


def _find_sound_file(filenames):
    for sound_dir in _sound_dirs():
        for filename in filenames:
            path = os.path.join(sound_dir, filename)
            if os.path.exists(path):
                return path
    return None


def init_audio():
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()
        return True
    except pygame.error:
        return False


def load_sounds_once():
    global _loaded
    if _loaded:
        return
    _loaded = True
    if not init_audio():
        return
    for name, filenames in SOUND_FILES.items():
        path = _find_sound_file(filenames)
        if path is None:
            _sounds[name] = None
            continue
        try:
            sound = pygame.mixer.Sound(path)
            sound.set_volume(SFX_VOLUME)
            _sounds[name] = sound
        except pygame.error:
            _sounds[name] = None


def play_sound(name, volume=None, cooldown_ms=80):
    load_sounds_once()
    sound = _sounds.get(name)
    if sound is None:
        return
    now = pygame.time.get_ticks()
    last = _last_played.get(name, -cooldown_ms)
    if now - last < cooldown_ms:
        return
    _last_played[name] = now
    if volume is not None:
        sound.set_volume(max(0.0, min(1.0, volume)))
    else:
        sound.set_volume(SFX_VOLUME)
    try:
        sound.play()
    except pygame.error:
        pass


def play_progress_sound(streak=1):
    boost = min(0.25, max(0, streak - 1) * 0.05)
    play_sound("correct_place", SFX_VOLUME + boost, cooldown_ms=45)


def start_background_music():
    global _music_loaded
    if not init_audio():
        return
    path = _find_sound_file(["background_music.mp3"])
    if path is None:
        return
    try:
        if not _music_loaded:
            pygame.mixer.music.load(path)
            _music_loaded = True
        pygame.mixer.music.set_volume(MUSIC_VOLUME)
        pygame.mixer.music.play(-1)
    except pygame.error:
        _music_loaded = False


def lower_music(volume=0.08):
    if not init_audio():
        return
    try:
        pygame.mixer.music.set_volume(max(0.0, min(1.0, volume)))
    except pygame.error:
        pass


def restore_music():
    if not init_audio():
        return
    try:
        pygame.mixer.music.set_volume(MUSIC_VOLUME)
    except pygame.error:
        pass


def stop_music():
    if not init_audio():
        return
    try:
        pygame.mixer.music.stop()
    except pygame.error:
        pass


def play_game_complete():
    stop_timer_tension()
    stop_music()
    play_sound("game_complete", SFX_VOLUME, cooldown_ms=1000)


def reset_timer_tension():
    global _timer_last_second, _timer_time_up_played, _tension_channel
    _timer_last_second = None
    _timer_time_up_played = False
    stop_timer_tension()


def stop_timer_tension():
    global _tension_channel
    if _tension_channel is not None:
        try:
            _tension_channel.stop()
        except pygame.error:
            pass
    _tension_channel = None
    for name in ("tick_tock", "time_deep", "time_up", "tension_loop"):
        sound = _sounds.get(name)
        if sound is not None:
            try:
                sound.stop()
            except pygame.error:
                pass


def _update_tension_loop(seconds_left):
    global _tension_channel
    load_sounds_once()
    tension_sound = _sounds.get("tension_loop")
    if seconds_left > 30 or tension_sound is None:
        stop_timer_tension()
        return
    volume = 0.28 if seconds_left > 15 else 0.48
    if seconds_left <= 10:
        volume = 0.62
    tension_sound.set_volume(volume)
    if _tension_channel is None or not _tension_channel.get_busy():
        try:
            _tension_channel = tension_sound.play(-1)
        except pygame.error:
            _tension_channel = None


def update_timer_tension(time_left):
    global _timer_last_second, _timer_time_up_played
    seconds_left = max(0, int(time_left))
    if seconds_left > 60:
        reset_timer_tension()
        return
    if seconds_left <= 0:
        stop_timer_tension()
        if not _timer_time_up_played:
            play_sound("time_up", 0.8, cooldown_ms=1000)
            _timer_time_up_played = True
        return
    _update_tension_loop(seconds_left)
    if _timer_last_second == seconds_left:
        return
    _timer_last_second = seconds_left
    if seconds_left <= 5:
        volume = 0.72 + (5 - seconds_left) * 0.05
    elif seconds_left <= 10:
        volume = 0.70
    elif seconds_left <= 15:
        volume = 0.62
    elif seconds_left <= 30:
        volume = 0.50
    else:
        volume = 0.30
    if seconds_left <= 10:
        play_sound("time_deep", volume, cooldown_ms=120)
    else:
        play_sound("tick_tock", volume, cooldown_ms=120)
