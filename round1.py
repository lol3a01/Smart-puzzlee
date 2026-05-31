import math
import os
import random
import sys
from dataclasses import dataclass

import pygame
import sound_manager


WIDTH, HEIGHT = 930, 720
FPS = 60
GRID = 4
BOARD_SIZE = 500
BOARD_X = (WIDTH - BOARD_SIZE) // 2
BOARD_Y = 138
TILE_SIZE = BOARD_SIZE // GRID
GATE_RESHUFFLE_EVERY = 3
ROUND_START_SECONDS = 180
ROUND_DECREASE_PER_LEVEL = 8
ROUND_MIN_SECONDS = 45
TOTAL_HINTS = 3
POP_DURATION = 0.30
POP_SCALE = 0.18
SCORE_FILE = "score_state.txt"

BG_TOP_BASE = (168, 196, 224)
BG_BOTTOM_BASE = (196, 220, 245)
PANEL = (19, 26, 40, 210)
TEXT = (230, 238, 250)
HEADER_TEXT = (236, 244, 255)
ACCENT = (112, 215, 255)
TELEPORT_COLOR = (89, 227, 255)


@dataclass
class Tile:
    tile_id: int
    correct_cell: tuple[int, int]
    cell: tuple[int, int]
    color: tuple[int, int, int]
    image: pygame.Surface | None = None

    def __post_init__(self):
        self.anim_px = pygame.Vector2(*board_to_px(self.cell))
        self.target_px = pygame.Vector2(self.anim_px)
        self.dragging = False
        self.drag_offset = pygame.Vector2(0, 0)
        self.active = False
        self.locked = False
        self.pop_timer = 0.0


@dataclass
class GateFx:
    pos: pygame.Vector2
    timer: float


def board_to_px(cell):
    c, r = cell
    return BOARD_X + c * TILE_SIZE + TILE_SIZE // 2, BOARD_Y + r * TILE_SIZE + TILE_SIZE // 2


def px_to_board(pos):
    x, y = pos
    c = int((x - BOARD_X) // TILE_SIZE)
    r = int((y - BOARD_Y) // TILE_SIZE)
    if 0 <= c < GRID and 0 <= r < GRID:
        return c, r
    return None


def create_gradient_background(size):
    return create_round_background(size, 1)


def create_round_background(size, round_id):
    surf = pygame.Surface(size)
    w, h = size
    darken = min((round_id - 1) * 12, 110)
    top_color = tuple(max(0, channel - darken) for channel in BG_TOP_BASE)
    bottom_color = tuple(max(0, channel - darken) for channel in BG_BOTTOM_BASE)
    for y in range(h):
        t = y / max(h - 1, 1)
        r = int(top_color[0] * (1 - t) + bottom_color[0] * t)
        g = int(top_color[1] * (1 - t) + bottom_color[1] * t)
        b = int(top_color[2] * (1 - t) + bottom_color[2] * t)
        pygame.draw.line(surf, (r, g, b), (0, y), (w, y))
    return surf


def generate_tile_color(c, r):
    base = 60 + int((c / (GRID - 1)) * 120)
    green = 90 + int((r / (GRID - 1)) * 100)
    blue = 130 + int(((c + r) / (2 * (GRID - 1))) * 80)
    return base, green, blue


def rounded_rect(surface, rect, color, radius=14):
    pygame.draw.rect(surface, color, rect, border_radius=radius)


def draw_blurred_panel(surface, rect, tint_color, border_color, radius=16, blur_div=22):
    sample = surface.subsurface(rect).copy()
    small_w = max(1, rect.w // blur_div)
    small_h = max(1, rect.h // blur_div)
    blurred = pygame.transform.smoothscale(sample, (small_w, small_h))
    blurred = pygame.transform.smoothscale(blurred, (rect.w, rect.h))
    tiny_w = max(1, small_w // 2)
    tiny_h = max(1, small_h // 2)
    blurred = pygame.transform.smoothscale(blurred, (tiny_w, tiny_h))
    blurred = pygame.transform.smoothscale(blurred, (rect.w, rect.h))

    panel = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    panel.blit(blurred, (0, 0))

    tint = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    rounded_rect(tint, tint.get_rect(), tint_color, radius)
    panel.blit(tint, (0, 0))

    mask = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    rounded_rect(mask, mask.get_rect(), (255, 255, 255, 255), radius)
    panel.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    surface.blit(panel, rect.topleft)
    pygame.draw.rect(surface, border_color, rect, 2, border_radius=radius)


def draw_text(surface, text, font, color, pos):
    img = font.render(text, True, color)
    surface.blit(img, pos)


def load_background_image(size):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidate_paths = [
        os.path.join(base_dir, "asaets", "wood2.jpg"),
        os.path.join(base_dir, "assets", "wood2.jpg"),
        os.path.join(base_dir, "wood2.jpg"),
        os.path.join(base_dir, "asaets", "wood.jpg"),
        os.path.join(base_dir, "assets", "wood.jpg"),
        os.path.join(base_dir, "wood.jpg"),
    ]
    img_path = None
    for path in candidate_paths:
        if os.path.exists(path):
            img_path = path
            break

    if img_path is None:
        return None, None

    try:
        image = pygame.image.load(img_path).convert()
    except (pygame.error, OSError):
        return None, None

    return pygame.transform.smoothscale(image, size), img_path


def sample_avg_color(surface, rect):
    clipped = rect.clip(surface.get_rect())
    if clipped.w <= 0 or clipped.h <= 0:
        return 128, 140, 160
    sample = surface.subsurface(clipped).copy()
    pixel = pygame.transform.smoothscale(sample, (1, 1)).get_at((0, 0))
    return pixel.r, pixel.g, pixel.b


def text_color_for_bg(rgb):
    luminance = rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114
    if luminance >= 145:
        return (18, 26, 38)
    return (236, 244, 255)


def panel_style_from_bg(rgb):
    tint = (max(0, rgb[0] - 72), max(0, rgb[1] - 72), max(0, rgb[2] - 72), 145)
    border = (min(255, rgb[0] + 36), min(255, rgb[1] + 36), min(255, rgb[2] + 36), 178)
    text = text_color_for_bg(rgb)
    return tint, border, text


def build_ui_theme(bg_surface):
    header_rgb = sample_avg_color(bg_surface, pygame.Rect(0, 0, WIDTH, 150))
    footer_rgb = sample_avg_color(bg_surface, pygame.Rect(0, HEIGHT - 130, WIDTH, 130))

    header_tint, header_border, header_text = panel_style_from_bg(header_rgb)
    footer_tint, footer_border, footer_text = panel_style_from_bg(footer_rgb)
    subtitle_text = (
        min(255, header_text[0] + 26),
        min(255, header_text[1] + 26),
        min(255, header_text[2] + 26),
    )
    divider = (
        min(255, header_border[0] + 10),
        min(255, header_border[1] + 10),
        min(255, header_border[2] + 10),
        180,
    )

    return {
        "header_tint": header_tint,
        "header_border": header_border,
        "header_text": header_text,
        "subtitle_text": subtitle_text,
        "footer_tint": footer_tint,
        "footer_border": footer_border,
        "footer_text": footer_text,
        "divider": divider,
    }


def load_puzzle_image_tiles():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidate_paths = [
        os.path.join(base_dir, "asaets", "pink.jpg"),
        os.path.join(base_dir, "assets", "pink.jpg"),
        os.path.join(base_dir, "pink.jpg"),
    ]
    img_path = None
    for path in candidate_paths:
        if os.path.exists(path):
            img_path = path
            break

    if img_path is None:
        return {}, None

    try:
        image = pygame.image.load(img_path).convert()
    except (pygame.error, OSError):
        return {}, None
    image_size = GRID * TILE_SIZE
    square = pygame.transform.smoothscale(image, (image_size, image_size))

    tile_images = {}
    for r in range(GRID):
        for c in range(GRID):
            area = pygame.Rect(c * TILE_SIZE, r * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            tile_images[(c, r)] = square.subsurface(area).copy()
    return tile_images, img_path


def create_tiles(tile_images):
    tiles = []
    idx = 0
    for r in range(GRID):
        for c in range(GRID):
            tiles.append(Tile(idx, (c, r), (c, r), generate_tile_color(c, r), tile_images.get((c, r))))
            idx += 1
    return tiles


def get_tile_at_cell(tiles, cell):
    for tile in tiles:
        if tile.cell == cell:
            return tile
    return None


def shuffle_tiles(tiles):
    cells = [(c, r) for r in range(GRID) for c in range(GRID)]
    random.shuffle(cells)
    for tile, cell in zip(tiles, cells):
        tile.cell = cell
        tile.target_px = pygame.Vector2(board_to_px(cell))
        tile.anim_px = pygame.Vector2(tile.target_px)
        tile.locked = False
        tile.pop_timer = 0.0
    update_tile_locks(tiles, trigger_pop=False)


def assign_teleport_gate(tiles):
    return random.choice([tile.cell for tile in tiles])


def choose_guided_destination(tile, tiles):
    choices = []
    for r in range(GRID):
        for c in range(GRID):
            cell = (c, r)
            if cell == tile.cell:
                continue
            occupant = get_tile_at_cell(tiles, cell)
            if occupant is not None and occupant.locked:
                continue
            choices.append(cell)

    if not choices:
        return None

    cc, rr = tile.correct_cell
    ranked = sorted(choices, key=lambda cell: abs(cell[0] - cc) + abs(cell[1] - rr))
    return random.choice(ranked[:4])


def solved(tiles):
    return all(tile.cell == tile.correct_cell for tile in tiles)


def update_tile_locks(tiles, trigger_pop=True):
    for tile in tiles:
        was_locked = tile.locked
        now_locked = tile.cell == tile.correct_cell
        tile.locked = now_locked
        if now_locked and (not was_locked) and trigger_pop:
            tile.pop_timer = POP_DURATION
        elif not now_locked:
            tile.pop_timer = 0.0


def round_seconds(round_id):
    return max(ROUND_MIN_SECONDS, ROUND_START_SECONDS - (round_id - 1) * ROUND_DECREASE_PER_LEVEL)


def format_time(total_seconds):
    seconds = max(0, int(total_seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def score_file_path():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, SCORE_FILE)


def load_score():
    path = score_file_path()
    if not os.path.exists(path):
        return 0
    try:
        with open(path, "r", encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return 0


def save_score(score):
    path = score_file_path()
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(int(score)))
    except OSError:
        pass


def count_locked(tiles):
    return sum(1 for tile in tiles if tile.locked)


def use_hint(tiles):
    candidates = []
    for tile in tiles:
        if tile.locked or tile.cell == tile.correct_cell:
            continue
        other = get_tile_at_cell(tiles, tile.correct_cell)
        if other is None or not other.locked:
            candidates.append(tile)

    if not candidates:
        return False

    tile = random.choice(candidates)
    other = get_tile_at_cell(tiles, tile.correct_cell)
    if other and other is not tile:
        other.cell, tile.cell = tile.cell, other.cell
        other.target_px = pygame.Vector2(board_to_px(other.cell))
        tile.target_px = pygame.Vector2(board_to_px(tile.cell))
    else:
        tile.cell = tile.correct_cell
        tile.target_px = pygame.Vector2(board_to_px(tile.cell))
    update_tile_locks(tiles, trigger_pop=True)
    return True


def draw_tile(surface, tile, font_small):
    x, y = tile.anim_px
    shadow_strength = 80 if tile.active else 52
    shadow = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
    rounded_rect(shadow, shadow.get_rect(), (0, 0, 0, shadow_strength), 16)
    surface.blit(shadow, (x - TILE_SIZE // 2 + 5, y - TILE_SIZE // 2 + 8))

    tile_surf = pygame.Surface((TILE_SIZE - 8, TILE_SIZE - 8), pygame.SRCALPHA)
    if tile.image is not None:
        img = pygame.transform.smoothscale(tile.image, (TILE_SIZE - 8, TILE_SIZE - 8))
        tile_surf.blit(img, (0, 0))
        if not tile.locked:
            border = pygame.Surface((TILE_SIZE - 8, TILE_SIZE - 8), pygame.SRCALPHA)
            rounded_rect(border, border.get_rect(), (255, 255, 255, 30), 14)
            tile_surf.blit(border, (0, 0))
    else:
        rounded_rect(tile_surf, tile_surf.get_rect(), tile.color + (255,), 14)
        c, r = tile.correct_cell
        label = font_small.render(f"{r * GRID + c + 1}", True, (250, 250, 250))
        tile_surf.blit(label, (12, 10))

    if tile.active:
        glow_size = TILE_SIZE + 28 + int(8 * math.sin(pygame.time.get_ticks() * 0.01))
        glow = pygame.Surface((glow_size, glow_size), pygame.SRCALPHA)
        pygame.draw.circle(glow, (*ACCENT, 38), (glow_size // 2, glow_size // 2), glow_size // 2)
        surface.blit(glow, (x - glow_size // 2, y - glow_size // 2), special_flags=pygame.BLEND_RGBA_ADD)

    if tile.locked:
        lock_border = pygame.Surface((TILE_SIZE - 8, TILE_SIZE - 8), pygame.SRCALPHA)
        pygame.draw.rect(lock_border, (92, 215, 166, 165), lock_border.get_rect(), 4, border_radius=14)
        lock_fill = pygame.Surface((TILE_SIZE - 8, TILE_SIZE - 8), pygame.SRCALPHA)
        rounded_rect(lock_fill, lock_fill.get_rect(), (10, 28, 26, 50), 14)
        tile_surf.blit(lock_fill, (0, 0))
        tile_surf.blit(lock_border, (0, 0))

        shine = pygame.Surface((TILE_SIZE - 8, TILE_SIZE - 8), pygame.SRCALPHA)
        sweep = (pygame.time.get_ticks() * 0.22) % (TILE_SIZE + 28) - 18
        pygame.draw.line(shine, (255, 255, 255, 92), (int(sweep), 0), (int(sweep - 30), TILE_SIZE - 8), 8)
        pygame.draw.line(shine, (210, 255, 238, 58), (int(sweep + 10), 0), (int(sweep - 20), TILE_SIZE - 8), 4)
        tile_surf.blit(shine, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)

    scale = 1.0
    if tile.pop_timer > 0:
        t = tile.pop_timer / POP_DURATION
        scale = 1.0 + POP_SCALE * t

        pulse_radius = int((TILE_SIZE // 2) + 24 * t)
        pulse = pygame.Surface((pulse_radius * 2 + 8, pulse_radius * 2 + 8), pygame.SRCALPHA)
        pygame.draw.circle(
            pulse,
            (118, 255, 188, int(120 * t)),
            (pulse_radius + 4, pulse_radius + 4),
            pulse_radius,
            4,
        )
        surface.blit(pulse, (x - pulse_radius - 4, y - pulse_radius - 4), special_flags=pygame.BLEND_RGBA_ADD)

    if scale != 1.0:
        sw = max(8, int((TILE_SIZE - 8) * scale))
        sh = max(8, int((TILE_SIZE - 8) * scale))
        scaled = pygame.transform.smoothscale(tile_surf, (sw, sh))
        surface.blit(scaled, scaled.get_rect(center=(x, y)).topleft)
    else:
        surface.blit(tile_surf, tile_surf.get_rect(center=(x, y)).topleft)


def draw_board_grid(surface):
    board_rect = pygame.Rect(BOARD_X, BOARD_Y, BOARD_SIZE, BOARD_SIZE)
    glass = pygame.Surface((BOARD_SIZE, BOARD_SIZE), pygame.SRCALPHA)
    rounded_rect(glass, glass.get_rect(), (255, 255, 255, 24), 24)
    surface.blit(glass, board_rect.topleft)
    for i in range(GRID + 1):
        x = BOARD_X + i * TILE_SIZE
        y = BOARD_Y + i * TILE_SIZE
        pygame.draw.line(surface, (255, 255, 255, 30), (x, BOARD_Y), (x, BOARD_Y + BOARD_SIZE), 1)
        pygame.draw.line(surface, (255, 255, 255, 30), (BOARD_X, y), (BOARD_X + BOARD_SIZE, y), 1)


def draw_teleport_gate(surface, gate_cell, pulse):
    cx, cy = board_to_px(gate_cell)
    radius = 22 + int(3 * math.sin(pulse + cx * 0.01))
    pygame.draw.circle(surface, (*TELEPORT_COLOR, 40), (cx, cy), radius + 12)
    pygame.draw.circle(surface, TELEPORT_COLOR, (cx, cy), radius, 2)
    f = pygame.font.SysFont("segoeui", 20, bold=True)
    label = f.render("T", True, TELEPORT_COLOR)
    surface.blit(label, label.get_rect(center=(cx, cy)))


def animate_tiles(tiles, dt):
    speed = min(dt * 12.0, 1.0)
    for tile in tiles:
        if not tile.dragging:
            tile.anim_px = tile.anim_px.lerp(tile.target_px, speed)
        if tile.pop_timer > 0:
            tile.pop_timer = max(0.0, tile.pop_timer - dt)


def handle_teleport(tile, tiles, gate_cell, fx_list):
    if tile.cell != gate_cell:
        return
    fx_list.append(GateFx(pygame.Vector2(board_to_px(tile.cell)), 0.35))
    dst = choose_guided_destination(tile, tiles)
    if dst is None:
        return
    other = get_tile_at_cell(tiles, dst)
    if other:
        other.cell = tile.cell
        other.target_px = pygame.Vector2(board_to_px(other.cell))
    tile.cell = dst
    tile.target_px = pygame.Vector2(board_to_px(dst))
    update_tile_locks(tiles, trigger_pop=True)


def draw_fx(surface, fx_list, dt):
    for fx in fx_list[:]:
        fx.timer -= dt
        if fx.timer <= 0:
            fx_list.remove(fx)
            continue
        p = fx.timer / 0.35
        radius = int(50 * (1 - p)) + 14
        alpha = int(120 * p)
        ring = pygame.Surface((radius * 2 + 4, radius * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(ring, (*TELEPORT_COLOR, alpha), (radius + 2, radius + 2), radius, 3)
        surface.blit(ring, (fx.pos.x - radius - 2, fx.pos.y - radius - 2))


def draw_completion_modal(surface, font_h1, font_p, font_small):
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((4, 7, 12, 88))
    surface.blit(overlay, (0, 0))

    modal_rect = pygame.Rect(0, 0, 420, 230)
    modal_rect.center = (WIDTH // 2, HEIGHT // 2)
    panel = pygame.Surface((modal_rect.w, modal_rect.h), pygame.SRCALPHA)
    rounded_rect(panel, panel.get_rect(), (0, 0, 0, 165), 18)
    surface.blit(panel, modal_rect.topleft)

    title_img = font_h1.render("You're successful", True, (255, 255, 255))
    title_rect = title_img.get_rect(center=(modal_rect.centerx, modal_rect.y + 66))
    surface.blit(title_img, title_rect)

    subtitle_img = font_p.render("go to the second round", True, (255, 255, 255))
    subtitle_rect = subtitle_img.get_rect(center=(modal_rect.centerx, modal_rect.y + 108))
    surface.blit(subtitle_img, subtitle_rect)

    next_rect = pygame.Rect(0, 0, 140, 48)
    next_rect.center = (modal_rect.centerx, modal_rect.y + 172)
    pygame.draw.rect(surface, (255, 255, 255, 44), next_rect, border_radius=12)
    pygame.draw.rect(surface, (255, 255, 255), next_rect, 2, border_radius=12)
    next_img = font_small.render("Next", True, (12, 18, 26))
    surface.blit(next_img, next_img.get_rect(center=next_rect.center))
    return next_rect


def play_round2_loading(screen, clock, bg, title_font, text_font):
    start_ticks = pygame.time.get_ticks()
    duration_ms = 3000

    while pygame.time.get_ticks() - start_ticks < duration_ms:
        dt_ms = clock.tick(FPS)
        _ = dt_ms
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()

        elapsed = pygame.time.get_ticks() - start_ticks
        phase = elapsed / 240.0

        screen.blit(bg, (0, 0))
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((8, 12, 20, 120))
        screen.blit(overlay, (0, 0))

        title = title_font.render("Loading Round 2", True, (255, 255, 255))
        screen.blit(title, title.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 34)))

        dot_base_x = WIDTH // 2 - 36
        dot_y = HEIGHT // 2 + 18
        for i in range(3):
            offset = (phase + i * 0.9) % 3.0
            x = dot_base_x + int(offset * 24)
            alpha = 120 + int(120 * max(0.0, 1.0 - abs(1.5 - offset) / 1.5))
            dot = pygame.Surface((16, 16), pygame.SRCALPHA)
            pygame.draw.circle(dot, (255, 255, 255, alpha), (8, 8), 6)
            screen.blit(dot, (x, dot_y))

        tip = text_font.render("please wait...", True, (230, 238, 250))
        screen.blit(tip, tip.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 58)))
        pygame.display.flip()


def main():
    pygame.init()
    sound_manager.restore_music()
    sound_manager.reset_timer_tension()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Fragment Flux - Round 1")
    clock = pygame.time.Clock()

    round_id = 1
    bg_image, _ = load_background_image((WIDTH, HEIGHT))
    bg = bg_image if bg_image is not None else create_round_background((WIDTH, HEIGHT), round_id)
    ui_theme = build_ui_theme(bg)
    font_h1 = pygame.font.SysFont("segoeui", 42, bold=True)
    font_p = pygame.font.SysFont("segoeui", 22)
    font_hud = pygame.font.SysFont("segoeui", 25)
    font_small = pygame.font.SysFont("segoeui", 18, bold=True)

    tile_images, _ = load_puzzle_image_tiles()
    tiles = create_tiles(tile_images)
    shuffle_tiles(tiles)
    gate_cell = assign_teleport_gate(tiles)

    dragging_tile = None
    moves = 0
    gate_counter = GATE_RESHUFFLE_EVERY
    fx_list = []
    time_left = float(round_seconds(round_id))
    hints_left = TOTAL_HINTS
    score = load_score()
    correct_streak = 0
    wrong_streak = 0
    completion_sound_played = False
    next_button_rect = pygame.Rect(0, 0, 0, 0)
    hint_button_rect = pygame.Rect(0, 0, 0, 0)

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        if not solved(tiles):
            time_left = max(0.0, time_left - dt)
            sound_manager.update_timer_tension(time_left)
        else:
            sound_manager.stop_timer_tension()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_r:
                shuffle_tiles(tiles)
                gate_cell = assign_teleport_gate(tiles)
                moves = 0
                gate_counter = GATE_RESHUFFLE_EVERY
                time_left = float(round_seconds(round_id))
                sound_manager.reset_timer_tension()
                correct_streak = 0
                wrong_streak = 0

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if solved(tiles):
                    if next_button_rect.collidepoint(event.pos):
                        sound_manager.play_sound("button_click", cooldown_ms=120)
                        sound_manager.play_sound("next_round", cooldown_ms=1000)
                        play_round2_loading(screen, clock, bg, font_h1, font_p)
                        import round2

                        round2.main()
                        running = False
                    continue

                if time_left <= 0:
                    continue

                if hints_left > 0 and hint_button_rect.collidepoint(event.pos):
                    if use_hint(tiles):
                        hints_left -= 1
                    continue

                mx, my = event.pos
                clicked_locked = False
                for tile in reversed(tiles):
                    if tile.locked:
                        rect = pygame.Rect(0, 0, TILE_SIZE - 6, TILE_SIZE - 6)
                        rect.center = tile.anim_px
                        if rect.collidepoint(mx, my):
                            clicked_locked = True
                        continue
                    rect = pygame.Rect(0, 0, TILE_SIZE - 6, TILE_SIZE - 6)
                    rect.center = tile.anim_px
                    if rect.collidepoint(mx, my):
                        dragging_tile = tile
                        tile.dragging = True
                        tile.active = True
                        tile.drag_offset = pygame.Vector2(tile.anim_px.x - mx, tile.anim_px.y - my)
                        sound_manager.play_sound("piece_pick", cooldown_ms=80)
                        break
                if clicked_locked:
                    sound_manager.play_sound("locked_piece", cooldown_ms=180)

            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1 and dragging_tile:
                tile = dragging_tile
                tile.dragging = False
                tile.active = False
                target_cell = px_to_board(tile.anim_px)
                before_locked = count_locked(tiles)

                if target_cell is None:
                    tile.target_px = pygame.Vector2(board_to_px(tile.cell))
                else:
                    other = get_tile_at_cell(tiles, target_cell)
                    if other and other is not tile:
                        if other.locked:
                            tile.target_px = pygame.Vector2(board_to_px(tile.cell))
                        else:
                            other.cell, tile.cell = tile.cell, other.cell
                            other.target_px = pygame.Vector2(board_to_px(other.cell))
                            tile.target_px = pygame.Vector2(board_to_px(tile.cell))
                    else:
                        tile.cell = target_cell
                        tile.target_px = pygame.Vector2(board_to_px(tile.cell))

                    handle_teleport(tile, tiles, gate_cell, fx_list)
                    update_tile_locks(tiles, trigger_pop=True)
                    moves += 1
                    gate_counter -= 1
                    if gate_counter <= 0:
                        gate_cell = assign_teleport_gate(tiles)
                        gate_counter = GATE_RESHUFFLE_EVERY

                    after_locked = count_locked(tiles)
                    gained_lock = after_locked > before_locked
                    if gained_lock:
                        correct_streak += 1
                        wrong_streak = 0
                        score += 20 if correct_streak >= 2 else 10
                        sound_manager.play_progress_sound(correct_streak)
                    else:
                        correct_streak = 0
                        wrong_streak += 1
                        sound_manager.play_sound("wrong_place", cooldown_ms=130)
                        if wrong_streak >= 3:
                            score -= 2
                            wrong_streak = 0
                    save_score(score)

                dragging_tile = None

            elif event.type == pygame.MOUSEMOTION and dragging_tile and dragging_tile.dragging:
                mx, my = event.pos
                dragging_tile.anim_px.xy = mx + dragging_tile.drag_offset.x, my + dragging_tile.drag_offset.y

        animate_tiles(tiles, dt)

        screen.blit(bg, (0, 0))
        draw_board_grid(screen)
        draw_teleport_gate(screen, gate_cell, pygame.time.get_ticks() * 0.006)
        for tile in sorted(tiles, key=lambda t: t.dragging):
            draw_tile(screen, tile, font_small)
        draw_fx(screen, fx_list, dt)

        hud_left = 34
        hud_right = WIDTH - 34
        draw_text(screen, "Smart Puzzle", font_h1, ui_theme["header_text"], (hud_left, 28))
        draw_text(screen, "py lona & salsa", font_small, ui_theme["subtitle_text"], (hud_left + 4, 76))

        draw_text(screen, f"Portal In: {gate_counter} (every 3)", font_hud, ui_theme["header_text"], (hud_left + 350, 40))
        draw_text(screen, f"Time: {format_time(time_left)}", font_hud, ui_theme["header_text"], (hud_right - 180, 30))
        draw_text(screen, f"Moves: {moves}", font_hud, ui_theme["header_text"], (hud_right - 180, 58))
        draw_text(screen, f"Score: {score}", font_hud, ui_theme["header_text"], (hud_right - 180, 86))

        divider_surface = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        pygame.draw.line(divider_surface, (255, 255, 255, 140), (0, 118), (WIDTH, 118), 4)
        screen.blit(divider_surface, (0, 0))

        hints_y = BOARD_Y + BOARD_SIZE + 34
        draw_text(screen, "Hints", font_small, ui_theme["footer_text"], (BOARD_X + 4, hints_y - 10))
        for idx in range(TOTAL_HINTS):
            dot_x = BOARD_X + 82 + idx * 34
            dot_color = (132, 255, 201) if idx < hints_left else (70, 86, 108)
            pygame.draw.circle(screen, dot_color, (dot_x, hints_y), 10)

        hint_button_rect = pygame.Rect(0, 0, 164, 42)
        hint_button_rect.center = (BOARD_X + BOARD_SIZE - 78, hints_y)
        hint_color = (248, 252, 255) if hints_left > 0 and time_left > 0 and not solved(tiles) else (190, 199, 214)
        pygame.draw.rect(screen, hint_color, hint_button_rect, border_radius=10)
        pygame.draw.rect(screen, (170, 198, 232), hint_button_rect, 2, border_radius=10)
        hint_text = font_small.render("Use Hint", True, (10, 26, 40))
        screen.blit(hint_text, hint_text.get_rect(center=hint_button_rect.center))

        if solved(tiles):
            if not completion_sound_played:
                sound_manager.stop_timer_tension()
                sound_manager.lower_music()
                sound_manager.play_sound("round_complete", cooldown_ms=2000)
                completion_sound_played = True
            next_button_rect = draw_completion_modal(screen, font_h1, font_p, font_small)
        else:
            next_button_rect = pygame.Rect(0, 0, 0, 0)

        if time_left <= 0 and not solved(tiles):
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((6, 10, 20, 120))
            screen.blit(overlay, (0, 0))
            draw_text(screen, "Time Up", font_h1, (255, 230, 180), (WIDTH // 2 - 110, HEIGHT // 2 - 18))
            draw_text(screen, "Press R to retry this round", font_p, TEXT, (WIDTH // 2 - 150, HEIGHT // 2 + 26))

        pygame.display.flip()

    save_score(score)


if __name__ == "__main__":
    main()
