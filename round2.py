import math
import os
import random
import sys
from dataclasses import dataclass

import pygame
import sound_manager


WIDTH, HEIGHT = 930, 720
FPS = 60
COLS = 6
ROWS = 4
BOARD_WIDTH = 540
TILE_SIZE = BOARD_WIDTH // COLS
BOARD_HEIGHT = TILE_SIZE * ROWS
BOARD_X = (WIDTH - BOARD_WIDTH) // 2
BOARD_Y = 180
TOTAL_HINTS = 3
ROUND2_SECONDS = 165
GATE_RESHUFFLE_EVERY = 3
GATE_COUNT = 3
POP_DURATION = 0.30
POP_SCALE = 0.18
TELEPORT_COLOR = (89, 227, 255)
SCORE_FILE = "score_state.txt"


@dataclass
class Tile:
    tile_id: int
    correct_cell: tuple[int, int]
    cell: tuple[int, int]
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
    if 0 <= c < COLS and 0 <= r < ROWS:
        return c, r
    return None


def rounded_rect(surface, rect, color, radius=14):
    pygame.draw.rect(surface, color, rect, border_radius=radius)


def draw_text(surface, text, font, color, pos):
    img = font.render(text, True, color)
    surface.blit(img, pos)


def load_image_from_candidates(candidates):
    for path in candidates:
        if os.path.exists(path):
            try:
                return pygame.image.load(path).convert(), path
            except (pygame.error, OSError):
                return None, None
    return None, None


def load_background_image(size):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    bg, _ = load_image_from_candidates(
        [
            os.path.join(base_dir, "asaets", "wood2.jpg"),
            os.path.join(base_dir, "assets", "wood2.jpg"),
            os.path.join(base_dir, "wood2.jpg"),
            os.path.join(base_dir, "asaets", "wood.jpg"),
            os.path.join(base_dir, "assets", "wood.jpg"),
            os.path.join(base_dir, "wood.jpg"),
        ]
    )
    if bg is None:
        fallback = pygame.Surface(size)
        fallback.fill((24, 30, 44))
        return fallback
    return pygame.transform.smoothscale(bg, size)


def load_tile_images_from_filenames(filenames):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    image, _ = load_image_from_candidates(
        sum(
            [
                [
                    os.path.join(base_dir, "asaets", name),
                    os.path.join(base_dir, "assets", name),
                    os.path.join(base_dir, name),
                ]
                for name in filenames
            ],
            [],
        )
    )
    if image is None:
        return {}

    image_w = COLS * TILE_SIZE
    image_h = ROWS * TILE_SIZE
    square = pygame.transform.smoothscale(image, (image_w, image_h))
    tile_images = {}
    for r in range(ROWS):
        for c in range(COLS):
            area = pygame.Rect(c * TILE_SIZE, r * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            tile_images[(c, r)] = square.subsurface(area).copy()
    return tile_images


def create_tiles(tile_images):
    tiles = []
    idx = 0
    for r in range(ROWS):
        for c in range(COLS):
            tiles.append(Tile(idx, (c, r), (c, r), tile_images.get((c, r))))
            idx += 1
    return tiles


def get_tile_at_cell(tiles, cell):
    for tile in tiles:
        if tile.cell == cell:
            return tile
    return None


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


def shuffle_tiles(tiles):
    cells = [(c, r) for r in range(ROWS) for c in range(COLS)]
    random.shuffle(cells)
    for tile, cell in zip(tiles, cells):
        tile.cell = cell
        tile.target_px = pygame.Vector2(board_to_px(cell))
        tile.anim_px = pygame.Vector2(tile.target_px)
        tile.locked = False
        tile.pop_timer = 0.0
    update_tile_locks(tiles, trigger_pop=False)


def assign_teleport_gates(tiles):
    cells = [tile.cell for tile in tiles]
    random.shuffle(cells)
    return cells[: min(GATE_COUNT, len(cells))]


def choose_guided_destination(tile, tiles):
    choices = []
    for r in range(ROWS):
        for c in range(COLS):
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
    return random.choice(ranked[: max(4, COLS + 1)])


def handle_teleport(tile, tiles, gate_cells, fx_list):
    if tile.locked:
        return
    if tile.cell not in gate_cells:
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


def draw_board_grid(surface):
    board_rect = pygame.Rect(BOARD_X, BOARD_Y, BOARD_WIDTH, BOARD_HEIGHT)
    glass = pygame.Surface((BOARD_WIDTH, BOARD_HEIGHT), pygame.SRCALPHA)
    rounded_rect(glass, glass.get_rect(), (255, 255, 255, 18), 24)
    surface.blit(glass, board_rect.topleft)
    for i in range(COLS + 1):
        x = BOARD_X + i * TILE_SIZE
        pygame.draw.line(surface, (255, 255, 255, 26), (x, BOARD_Y), (x, BOARD_Y + BOARD_HEIGHT), 1)
    for i in range(ROWS + 1):
        y = BOARD_Y + i * TILE_SIZE
        pygame.draw.line(surface, (255, 255, 255, 26), (BOARD_X, y), (BOARD_X + BOARD_WIDTH, y), 1)


def draw_tile(surface, tile, font_small, mouse_pos):
    x, y = tile.anim_px
    shadow = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
    rounded_rect(shadow, shadow.get_rect(), (0, 0, 0, 58 if tile.active else 42), 12)
    surface.blit(shadow, (x - TILE_SIZE // 2 + 4, y - TILE_SIZE // 2 + 7))

    tile_surf = pygame.Surface((TILE_SIZE - 6, TILE_SIZE - 6), pygame.SRCALPHA)
    if tile.image is not None:
        img = pygame.transform.smoothscale(tile.image, (TILE_SIZE - 6, TILE_SIZE - 6))
        tile_surf.blit(img, (0, 0))
    else:
        rounded_rect(tile_surf, tile_surf.get_rect(), (110, 138, 172, 255), 10)
        c, r = tile.correct_cell
        tile_surf.blit(font_small.render(f"{r * GRID + c + 1}", True, (255, 255, 255)), (6, 6))

    if tile.locked:
        lock_border = pygame.Surface((TILE_SIZE - 6, TILE_SIZE - 6), pygame.SRCALPHA)
        pygame.draw.rect(lock_border, (92, 215, 166, 170), lock_border.get_rect(), 3, border_radius=10)
        lock_fill = pygame.Surface((TILE_SIZE - 6, TILE_SIZE - 6), pygame.SRCALPHA)
        rounded_rect(lock_fill, lock_fill.get_rect(), (10, 28, 26, 46), 10)
        tile_surf.blit(lock_fill, (0, 0))
        tile_surf.blit(lock_border, (0, 0))

        shine = pygame.Surface((TILE_SIZE - 6, TILE_SIZE - 6), pygame.SRCALPHA)
        sweep = (pygame.time.get_ticks() * 0.22) % (TILE_SIZE + 26) - 16
        pygame.draw.line(shine, (255, 255, 255, 95), (int(sweep), 0), (int(sweep - 28), TILE_SIZE - 6), 8)
        pygame.draw.line(shine, (210, 255, 238, 62), (int(sweep + 10), 0), (int(sweep - 18), TILE_SIZE - 6), 4)
        tile_surf.blit(shine, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)

    dist = math.hypot(mouse_pos[0] - x, mouse_pos[1] - y)
    blur_alpha = 0 if tile.locked else int(max(20, min(120, (dist / 200.0) * 120)))
    if tile.active:
        blur_alpha = max(0, blur_alpha - 55)
    blur_layer = pygame.Surface((TILE_SIZE - 6, TILE_SIZE - 6), pygame.SRCALPHA)
    rounded_rect(blur_layer, blur_layer.get_rect(), (235, 240, 255, blur_alpha), 10)
    tile_surf.blit(blur_layer, (0, 0))

    scale = 1.0
    if tile.pop_timer > 0:
        t = tile.pop_timer / POP_DURATION
        scale = 1.0 + POP_SCALE * t

    if scale != 1.0:
        sw = max(8, int((TILE_SIZE - 6) * scale))
        sh = max(8, int((TILE_SIZE - 6) * scale))
        scaled = pygame.transform.smoothscale(tile_surf, (sw, sh))
        surface.blit(scaled, scaled.get_rect(center=(x, y)).topleft)
    else:
        surface.blit(tile_surf, tile_surf.get_rect(center=(x, y)).topleft)


def draw_teleport_gates(surface, gate_cells, pulse):
    for idx, gate_cell in enumerate(gate_cells):
        cx, cy = board_to_px(gate_cell)
        phase = pulse + idx * 1.7
        radius = 14 + int(2 * math.sin(phase + cx * 0.01))
        pygame.draw.circle(surface, (*TELEPORT_COLOR, 38), (cx, cy), radius + 10)
        pygame.draw.circle(surface, TELEPORT_COLOR, (cx, cy), radius, 2)


def draw_fx(surface, fx_list, dt):
    for fx in fx_list[:]:
        fx.timer -= dt
        if fx.timer <= 0:
            fx_list.remove(fx)
            continue
        p = fx.timer / 0.35
        radius = int(42 * (1 - p)) + 12
        alpha = int(130 * p)
        ring = pygame.Surface((radius * 2 + 4, radius * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(ring, (*TELEPORT_COLOR, alpha), (radius + 2, radius + 2), radius, 3)
        surface.blit(ring, (fx.pos.x - radius - 2, fx.pos.y - radius - 2))


def animate_tiles(tiles, dt):
    speed = min(dt * 12.0, 1.0)
    for tile in tiles:
        if not tile.dragging:
            tile.anim_px = tile.anim_px.lerp(tile.target_px, speed)
        if tile.pop_timer > 0:
            tile.pop_timer = max(0.0, tile.pop_timer - dt)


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


def play_round3_loading(screen, clock, bg, title_font, text_font):
    start_ticks = pygame.time.get_ticks()
    duration_ms = 3000

    while pygame.time.get_ticks() - start_ticks < duration_ms:
        _ = clock.tick(FPS)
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

        title = title_font.render("Loading Round 3", True, (255, 255, 255))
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


def main(hints_left=TOTAL_HINTS):
    pygame.init()
    sound_manager.restore_music()
    sound_manager.reset_timer_tension()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Fragment Flux - Round 2")
    clock = pygame.time.Clock()

    bg = load_background_image((WIDTH, HEIGHT))
    font_h1 = pygame.font.SysFont("segoeui", 38, bold=True)
    font_p = pygame.font.SysFont("segoeui", 23)
    font_small = pygame.font.SysFont("segoeui", 17, bold=True)

    tiles = create_tiles(load_tile_images_from_filenames(["two.jpg"]))
    shuffle_tiles(tiles)
    gate_cells = assign_teleport_gates(tiles)

    dragging_tile = None
    moves = 0
    gate_counter = GATE_RESHUFFLE_EVERY
    fx_list = []
    time_left = float(ROUND2_SECONDS)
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
                gate_cells = assign_teleport_gates(tiles)
                moves = 0
                gate_counter = GATE_RESHUFFLE_EVERY
                time_left = float(ROUND2_SECONDS)
                sound_manager.reset_timer_tension()
                correct_streak = 0
                wrong_streak = 0

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if solved(tiles):
                    if next_button_rect.collidepoint(event.pos):
                        sound_manager.play_sound("button_click", cooldown_ms=120)
                        sound_manager.play_sound("next_round", cooldown_ms=1000)
                        play_round3_loading(screen, clock, bg, font_h1, font_p)
                        import round3

                        round3.main()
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

                    update_tile_locks(tiles, trigger_pop=True)
                    handle_teleport(tile, tiles, gate_cells, fx_list)
                    update_tile_locks(tiles, trigger_pop=True)
                    moves += 1
                    gate_counter -= 1
                    if gate_counter <= 0:
                        gate_cells = assign_teleport_gates(tiles)
                        gate_counter = GATE_RESHUFFLE_EVERY

                    after_locked = count_locked(tiles)
                    gained_lock = after_locked > before_locked
                    if gained_lock:
                        correct_streak += 1
                        wrong_streak = 0
                        score += 20 if correct_streak >= 2 else 10
                        time_left += 2.0
                        sound_manager.play_progress_sound(correct_streak)
                    else:
                        correct_streak = 0
                        wrong_streak += 1
                        sound_manager.play_sound("wrong_place", cooldown_ms=130)
                        if wrong_streak >= 3:
                            score -= 2
                            time_left = max(0.0, time_left - 2.0)
                            wrong_streak = 0
                    save_score(score)

                dragging_tile = None

            elif event.type == pygame.MOUSEMOTION and dragging_tile and dragging_tile.dragging:
                mx, my = event.pos
                dragging_tile.anim_px.xy = mx + dragging_tile.drag_offset.x, my + dragging_tile.drag_offset.y

        animate_tiles(tiles, dt)

        screen.blit(bg, (0, 0))
        draw_board_grid(screen)
        draw_teleport_gates(screen, gate_cells, pygame.time.get_ticks() * 0.008)

        mouse_pos = pygame.mouse.get_pos()
        for tile in sorted(tiles, key=lambda t: t.dragging):
            draw_tile(screen, tile, font_small, mouse_pos)
        draw_fx(screen, fx_list, dt)

        draw_text(screen, "Smart Puzzle", font_h1, (255, 255, 255), (32, 20))
        draw_text(screen, "Round 2", font_p, (255, 255, 255), (36, 62))
        draw_text(screen, f"Portal In: {gate_counter} (every 3)", font_p, (255, 255, 255), (356, 38))
        draw_text(screen, f"Time: {format_time(time_left)}", font_p, (255, 255, 255), (WIDTH - 185, 30))
        draw_text(screen, f"Moves: {moves}", font_p, (255, 255, 255), (WIDTH - 185, 56))
        draw_text(screen, f"Score: {score}", font_p, (255, 255, 255), (WIDTH - 185, 82))

        divider_surface = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        pygame.draw.line(divider_surface, (255, 255, 255, 140), (0, 118), (WIDTH, 118), 4)
        screen.blit(divider_surface, (0, 0))

        hints_y = BOARD_Y + BOARD_HEIGHT + 34
        draw_text(screen, "Hints", font_small, (255, 255, 255), (BOARD_X + 4, hints_y - 10))
        for idx in range(TOTAL_HINTS):
            dot_x = BOARD_X + 82 + idx * 34
            dot_color = (132, 255, 201) if idx < hints_left else (70, 86, 108)
            pygame.draw.circle(screen, dot_color, (dot_x, hints_y), 10)

        hint_button_rect = pygame.Rect(0, 0, 164, 42)
        hint_button_rect.center = (BOARD_X + BOARD_WIDTH - 78, hints_y)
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
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((4, 7, 12, 88))
            screen.blit(overlay, (0, 0))

            modal = pygame.Rect(0, 0, 420, 230)
            modal.center = (WIDTH // 2, HEIGHT // 2)
            panel = pygame.Surface((modal.w, modal.h), pygame.SRCALPHA)
            rounded_rect(panel, panel.get_rect(), (0, 0, 0, 165), 18)
            screen.blit(panel, modal.topleft)
            title_img = font_h1.render("You're successful", True, (255, 255, 255))
            screen.blit(title_img, title_img.get_rect(center=(modal.centerx, modal.y + 66)))
            subtitle_img = font_p.render("go to the final round", True, (255, 255, 255))
            screen.blit(subtitle_img, subtitle_img.get_rect(center=(modal.centerx, modal.y + 108)))
            next_button_rect = pygame.Rect(0, 0, 140, 48)
            next_button_rect.center = (modal.centerx, modal.y + 172)
            pygame.draw.rect(screen, (255, 255, 255, 44), next_button_rect, border_radius=12)
            pygame.draw.rect(screen, (255, 255, 255), next_button_rect, 2, border_radius=12)
            next_img = font_small.render("Next", True, (12, 18, 26))
            screen.blit(next_img, next_img.get_rect(center=next_button_rect.center))
        else:
            next_button_rect = pygame.Rect(0, 0, 0, 0)

        if time_left <= 0 and not solved(tiles):
            overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
            overlay.fill((6, 10, 20, 120))
            screen.blit(overlay, (0, 0))
            draw_text(screen, "Time Up", font_h1, (255, 230, 180), (WIDTH // 2 - 94, HEIGHT // 2 - 18))
            draw_text(screen, "Press R to retry this round", font_p, (230, 238, 250), (WIDTH // 2 - 145, HEIGHT // 2 + 26))

        pygame.display.flip()

    save_score(score)


if __name__ == "__main__":
    main()
