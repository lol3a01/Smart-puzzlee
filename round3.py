import os
import random
from dataclasses import dataclass

import pygame
import sound_manager


WIDTH, HEIGHT = 930, 720
FPS = 60
COLS = 8
ROWS = 4
BOARD_WIDTH = 560
TILE_SIZE = BOARD_WIDTH // COLS
BOARD_HEIGHT = TILE_SIZE * ROWS
BOARD_X = (WIDTH - BOARD_WIDTH) // 2
BOARD_Y = 150
STRIP_HEIGHT = 120
STRIP_Y = HEIGHT - STRIP_HEIGHT - 20
STRIP_TILE_GAP = 18
STRIP_VIEW_X = 28
STRIP_VIEW_W = WIDTH - 56
STRIP_SCROLL_STEP = 260
TOTAL_HINTS = 3
ROUND3_SECONDS = 180
POP_DURATION = 0.30
POP_SCALE = 0.18
SCORE_FILE = "score_state.txt"


@dataclass
class Tile:
    tile_id: int
    correct_cell: tuple[int, int]
    color: tuple[int, int, int]
    image: pygame.Surface | None = None

    def __post_init__(self):
        self.cell = None
        self.strip_pos = pygame.Vector2(0, 0)
        self.anim_px = pygame.Vector2(0, 0)
        self.target_px = pygame.Vector2(0, 0)
        self.dragging = False
        self.drag_offset = pygame.Vector2(0, 0)
        self.active = False
        self.locked = False
        self.pop_timer = 0.0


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
    bg, _ = load_image_from_candidates([
        os.path.join(base_dir, "asaets", "wood2.jpg"),
        os.path.join(base_dir, "assets", "wood2.jpg"),
        os.path.join(base_dir, "wood2.jpg"),
        os.path.join(base_dir, "asaets", "wood.jpg"),
        os.path.join(base_dir, "assets", "wood.jpg"),
        os.path.join(base_dir, "wood.jpg"),
    ])
    if bg is None:
        fallback = pygame.Surface(size)
        fallback.fill((24, 30, 44))
        return fallback
    return pygame.transform.smoothscale(bg, size)


def load_puzzle_image_tiles():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    image, _ = load_image_from_candidates([
        os.path.join(base_dir, "asaets", "roun.jpg"),
        os.path.join(base_dir, "assets", "roun.jpg"),
        os.path.join(base_dir, "roun.jpg"),
        os.path.join(base_dir, "asaets", "two.jpg"),
        os.path.join(base_dir, "assets", "two.jpg"),
        os.path.join(base_dir, "two.jpg"),
    ])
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


def generate_tile_color(c, r):
    base = 60 + int((c / (COLS - 1)) * 120)
    green = 90 + int((r / (ROWS - 1)) * 100)
    blue = 130 + int(((c + r) / (COLS + ROWS - 2)) * 80)
    return base, green, blue


def create_tiles(tile_images):
    tiles = []
    idx = 0
    for r in range(ROWS):
        for c in range(COLS):
            tiles.append(Tile(idx, (c, r), generate_tile_color(c, r), tile_images.get((c, r))))
            idx += 1
    return tiles


def place_tiles_in_strip(tiles):
    strip_rect = pygame.Rect(STRIP_VIEW_X, STRIP_Y, STRIP_VIEW_W, STRIP_HEIGHT)
    spots = []
    for i in range(len(tiles)):
        x = strip_rect.x + 58 + i * (TILE_SIZE + STRIP_TILE_GAP) + random.randint(-10, 10)
        y = strip_rect.centery + random.randint(-10, 10)
        spots.append((x, y))
    random.shuffle(spots)
    for tile, spot in zip(tiles, spots):
        tile.cell = None
        tile.locked = False
        tile.pop_timer = 0.0
        tile.strip_pos = pygame.Vector2(spot)
        tile.anim_px = pygame.Vector2(spot)
        tile.target_px = pygame.Vector2(spot)


def strip_content_width(tiles):
    if not tiles:
        return STRIP_VIEW_W
    return 116 + len(tiles) * (TILE_SIZE + STRIP_TILE_GAP)


def clamp_strip_offset(offset, tiles):
    min_offset = min(0, STRIP_VIEW_W - strip_content_width(tiles))
    return max(min_offset, min(0, offset))


def strip_screen_pos(tile, strip_offset):
    return pygame.Vector2(tile.strip_pos.x + strip_offset, tile.strip_pos.y)


def apply_strip_scroll(tiles, strip_offset):
    for tile in tiles:
        if not tile.locked and not tile.dragging:
            tile.target_px = strip_screen_pos(tile, strip_offset)


def solved(tiles):
    return all(tile.locked for tile in tiles)


def count_locked(tiles):
    return sum(1 for tile in tiles if tile.locked)


def get_locked_tile_at_cell(tiles, cell):
    for tile in tiles:
        if tile.locked and tile.cell == cell:
            return tile
    return None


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
    try:
        with open(score_file_path(), "w", encoding="utf-8") as f:
            f.write(str(int(score)))
    except OSError:
        pass


def use_hint(tiles):
    candidates = [tile for tile in tiles if not tile.locked]
    if not candidates:
        return False
    tile = random.choice(candidates)
    tile.cell = tile.correct_cell
    tile.locked = True
    tile.active = False
    tile.dragging = False
    tile.target_px = pygame.Vector2(board_to_px(tile.correct_cell))
    tile.anim_px = pygame.Vector2(tile.target_px)
    tile.pop_timer = POP_DURATION
    return True


def animate_tiles(tiles, dt):
    speed = min(dt * 12.0, 1.0)
    for tile in tiles:
        if not tile.dragging:
            tile.anim_px = tile.anim_px.lerp(tile.target_px, speed)
        if tile.pop_timer > 0:
            tile.pop_timer = max(0.0, tile.pop_timer - dt)


def draw_board_grid(surface):
    board_rect = pygame.Rect(BOARD_X, BOARD_Y, BOARD_WIDTH, BOARD_HEIGHT)
    panel = pygame.Surface((BOARD_WIDTH, BOARD_HEIGHT), pygame.SRCALPHA)
    rounded_rect(panel, panel.get_rect(), (255, 255, 255, 34), 20)
    surface.blit(panel, board_rect.topleft)
    pygame.draw.rect(surface, (255, 255, 255), board_rect, 3, border_radius=20)
    for i in range(COLS + 1):
        x = BOARD_X + i * TILE_SIZE
        pygame.draw.line(surface, (255, 255, 255, 72), (x, BOARD_Y), (x, BOARD_Y + BOARD_HEIGHT), 1)
    for i in range(ROWS + 1):
        y = BOARD_Y + i * TILE_SIZE
        pygame.draw.line(surface, (255, 255, 255, 72), (BOARD_X, y), (BOARD_X + BOARD_WIDTH, y), 1)


def strip_arrow_rects():
    strip_rect = pygame.Rect(STRIP_VIEW_X, STRIP_Y, STRIP_VIEW_W, STRIP_HEIGHT)
    left_rect = pygame.Rect(strip_rect.x + 10, strip_rect.centery - 24, 52, 48)
    right_rect = pygame.Rect(strip_rect.right - 62, strip_rect.centery - 24, 52, 48)
    return left_rect, right_rect


def draw_strip(surface, font_small):
    strip_rect = pygame.Rect(STRIP_VIEW_X, STRIP_Y, STRIP_VIEW_W, STRIP_HEIGHT)
    strip_panel = pygame.Surface((strip_rect.w, strip_rect.h), pygame.SRCALPHA)
    rounded_rect(strip_panel, strip_panel.get_rect(), (0, 0, 0, 118), 18)
    surface.blit(strip_panel, strip_rect.topleft)
    pygame.draw.rect(surface, (255, 255, 255), strip_rect, 2, border_radius=18)
    label = font_small.render("Pieces Strip", True, (255, 255, 255))
    surface.blit(label, (strip_rect.x + 16, strip_rect.y + 10))


def draw_strip_arrows(surface, font_small):
    left_rect, right_rect = strip_arrow_rects()
    pygame.draw.rect(surface, (0, 0, 0, 210), left_rect, border_radius=12)
    pygame.draw.rect(surface, (0, 0, 0, 210), right_rect, border_radius=12)
    pygame.draw.rect(surface, (255, 255, 255), left_rect, 2, border_radius=12)
    pygame.draw.rect(surface, (255, 255, 255), right_rect, 2, border_radius=12)
    pygame.draw.polygon(
        surface,
        (255, 255, 255),
        [
            (left_rect.centerx - 10, left_rect.centery),
            (left_rect.centerx + 8, left_rect.centery - 13),
            (left_rect.centerx + 8, left_rect.centery + 13),
        ],
    )
    pygame.draw.polygon(
        surface,
        (255, 255, 255),
        [
            (right_rect.centerx + 10, right_rect.centery),
            (right_rect.centerx - 8, right_rect.centery - 13),
            (right_rect.centerx - 8, right_rect.centery + 13),
        ],
    )


def draw_tile(surface, tile, font_small):
    x, y = tile.anim_px
    size = TILE_SIZE - 10
    if tile.dragging:
        shade = pygame.Surface((size + 18, size + 18), pygame.SRCALPHA)
        pygame.draw.rect(shade, (0, 0, 0, 90), shade.get_rect(), border_radius=14)
        surface.blit(shade, shade.get_rect(center=(x + 6, y + 8)).topleft)

    tile_surf = pygame.Surface((size, size), pygame.SRCALPHA)
    if tile.image is not None:
        img = pygame.transform.smoothscale(tile.image, (size, size))
        tile_surf.blit(img, (0, 0))
    else:
        rounded_rect(tile_surf, tile_surf.get_rect(), tile.color + (255,), 12)
        c, r = tile.correct_cell
        label = font_small.render(str(r * COLS + c + 1), True, (255, 255, 255))
        tile_surf.blit(label, (10, 8))

    pygame.draw.rect(tile_surf, (255, 255, 255, 82), tile_surf.get_rect(), 2, border_radius=12)
    if tile.locked:
        pygame.draw.rect(tile_surf, (92, 215, 166, 180), tile_surf.get_rect(), 4, border_radius=12)

    scale = 1.0
    if tile.pop_timer > 0:
        scale = 1.0 + POP_SCALE * (tile.pop_timer / POP_DURATION)
    if scale != 1.0:
        sw = int(size * scale)
        scaled = pygame.transform.smoothscale(tile_surf, (sw, sw))
        surface.blit(scaled, scaled.get_rect(center=(x, y)).topleft)
    else:
        surface.blit(tile_surf, tile_surf.get_rect(center=(x, y)).topleft)


def draw_tiles(surface, tiles, font_small):
    strip_rect = pygame.Rect(STRIP_VIEW_X, STRIP_Y, STRIP_VIEW_W, STRIP_HEIGHT)
    old_clip = surface.get_clip()
    surface.set_clip(strip_rect)
    for tile in [tile for tile in tiles if not tile.locked and not tile.dragging]:
        draw_tile(surface, tile, font_small)
    surface.set_clip(old_clip)
    for tile in [tile for tile in tiles if tile.locked]:
        draw_tile(surface, tile, font_small)
    for tile in [tile for tile in tiles if tile.dragging]:
        draw_tile(surface, tile, font_small)


def draw_completion_modal(surface, font_h1, font_p, font_small, score):
    overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    overlay.fill((4, 7, 12, 88))
    surface.blit(overlay, (0, 0))
    modal = pygame.Rect(0, 0, 420, 230)
    modal.center = (WIDTH // 2, HEIGHT // 2)
    panel = pygame.Surface((modal.w, modal.h), pygame.SRCALPHA)
    rounded_rect(panel, panel.get_rect(), (0, 0, 0, 170), 18)
    surface.blit(panel, modal.topleft)
    title_img = font_h1.render("Round Complete", True, (255, 255, 255))
    surface.blit(title_img, title_img.get_rect(center=(modal.centerx, modal.y + 68)))
    score_img = font_p.render(f"Score: {score}", True, (255, 255, 255))
    surface.blit(score_img, score_img.get_rect(center=(modal.centerx, modal.y + 112)))
    next_button_rect = pygame.Rect(0, 0, 140, 48)
    next_button_rect.center = (modal.centerx, modal.y + 172)
    pygame.draw.rect(surface, (255, 255, 255, 44), next_button_rect, border_radius=12)
    pygame.draw.rect(surface, (255, 255, 255), next_button_rect, 2, border_radius=12)
    next_img = font_small.render("Menu", True, (12, 18, 26))
    surface.blit(next_img, next_img.get_rect(center=next_button_rect.center))
    return next_button_rect


def main(hints_left=TOTAL_HINTS):
    pygame.init()
    sound_manager.restore_music()
    sound_manager.reset_timer_tension()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Fragment Flux - Round 3")
    clock = pygame.time.Clock()

    bg = load_background_image((WIDTH, HEIGHT))
    font_h1 = pygame.font.SysFont("segoeui", 42, bold=True)
    font_p = pygame.font.SysFont("segoeui", 22)
    font_small = pygame.font.SysFont("segoeui", 18, bold=True)

    tile_images = load_puzzle_image_tiles()
    tiles = create_tiles(tile_images)
    place_tiles_in_strip(tiles)

    dragging_tile = None
    moves = 0
    time_left = float(ROUND3_SECONDS)
    score = load_score()
    correct_streak = 0
    wrong_streak = 0
    strip_offset = 0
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
                place_tiles_in_strip(tiles)
                strip_offset = 0
                moves = 0
                time_left = float(ROUND3_SECONDS)
                sound_manager.reset_timer_tension()
                hints_left = TOTAL_HINTS
                correct_streak = 0
                wrong_streak = 0
            elif event.type == pygame.KEYDOWN and event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                if event.key == pygame.K_LEFT:
                    strip_offset += 90
                else:
                    strip_offset -= 90
                strip_offset = clamp_strip_offset(strip_offset, tiles)
                apply_strip_scroll(tiles, strip_offset)
            elif event.type == pygame.MOUSEWHEEL:
                strip_offset += event.y * 90
                strip_offset = clamp_strip_offset(strip_offset, tiles)
                apply_strip_scroll(tiles, strip_offset)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if solved(tiles):
                    if next_button_rect.collidepoint(event.pos):
                        sound_manager.play_sound("button_click", cooldown_ms=120)
                        score = 0
                        save_score(score)
                        running = False
                    continue
                if time_left <= 0:
                    continue
                left_arrow_rect, right_arrow_rect = strip_arrow_rects()
                if left_arrow_rect.collidepoint(event.pos):
                    strip_offset += STRIP_SCROLL_STEP
                    strip_offset = clamp_strip_offset(strip_offset, tiles)
                    apply_strip_scroll(tiles, strip_offset)
                    continue
                if right_arrow_rect.collidepoint(event.pos):
                    strip_offset -= STRIP_SCROLL_STEP
                    strip_offset = clamp_strip_offset(strip_offset, tiles)
                    apply_strip_scroll(tiles, strip_offset)
                    continue
                if hints_left > 0 and hint_button_rect.collidepoint(event.pos):
                    if use_hint(tiles):
                        hints_left -= 1
                        score += 10
                        save_score(score)
                    continue
                mx, my = event.pos
                clicked_locked = False
                for tile in reversed(tiles):
                    if tile.locked:
                        rect = pygame.Rect(0, 0, TILE_SIZE - 8, TILE_SIZE - 8)
                        rect.center = tile.anim_px
                        if rect.collidepoint(mx, my):
                            clicked_locked = True
                        continue
                    rect = pygame.Rect(0, 0, TILE_SIZE - 8, TILE_SIZE - 8)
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
                if target_cell is not None and target_cell == tile.correct_cell and get_locked_tile_at_cell(tiles, target_cell) is None:
                    tile.cell = target_cell
                    tile.locked = True
                    tile.target_px = pygame.Vector2(board_to_px(target_cell))
                    tile.pop_timer = POP_DURATION
                else:
                    tile.cell = None
                    tile.target_px = strip_screen_pos(tile, strip_offset)
                moves += 1
                after_locked = count_locked(tiles)
                if after_locked > before_locked:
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
        draw_text(screen, "Smart Puzzle", font_h1, (255, 255, 255), (32, 20))
        draw_text(screen, "Round 3 - Assembly Box", font_p, (255, 255, 255), (36, 62))
        draw_text(screen, f"Time: {format_time(time_left)}", font_p, (255, 255, 255), (WIDTH - 185, 30))
        draw_text(screen, f"Moves: {moves}", font_p, (255, 255, 255), (WIDTH - 185, 56))
        draw_text(screen, f"Score: {score}", font_p, (255, 255, 255), (WIDTH - 185, 82))
        pygame.draw.line(screen, (255, 255, 255, 140), (0, 118), (WIDTH, 118), 4)

        draw_board_grid(screen)
        apply_strip_scroll(tiles, strip_offset)
        draw_strip(screen, font_small)
        draw_tiles(screen, tiles, font_small)
        draw_strip_arrows(screen, font_small)

        hints_y = STRIP_Y - 32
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
                sound_manager.lower_music()
                sound_manager.play_sound("round_complete", cooldown_ms=2000)
                completion_sound_played = True
            next_button_rect = draw_completion_modal(screen, font_h1, font_p, font_small, score)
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
