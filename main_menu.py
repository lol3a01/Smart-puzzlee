import os
import sys

import pygame

import sound_manager


WIDTH, HEIGHT = 930, 720
FPS = 60


class Button:
    def __init__(self, text, center, size, font):
        self.text = text
        self.center = center
        self.size = size
        self.font = font
        self.rect = pygame.Rect(0, 0, size[0], size[1])
        self.rect.center = center
        self.was_hovered = False

    def draw(self, surface, mouse_pos):
        hovered = self.rect.collidepoint(mouse_pos)
        if hovered and not self.was_hovered:
            sound_manager.play_sound("button_hover", cooldown_ms=180)
        self.was_hovered = hovered
        scale = 1.07 if hovered else 1.0
        w = int(self.size[0] * scale)
        h = int(self.size[1] * scale)
        draw_rect = pygame.Rect(0, 0, w, h)
        draw_rect.center = self.center

        fill = (255, 255, 255, 235) if hovered else (255, 255, 255, 190)
        border = (255, 255, 255) if hovered else (225, 235, 250)
        text_color = (12, 18, 26)

        shadow = pygame.Surface((w + 22, h + 22), pygame.SRCALPHA)
        pygame.draw.rect(shadow, (0, 0, 0, 70), shadow.get_rect(), border_radius=18)
        surface.blit(shadow, shadow.get_rect(center=(self.center[0] + 4, self.center[1] + 7)).topleft)

        pygame.draw.rect(surface, fill, draw_rect, border_radius=16)
        pygame.draw.rect(surface, border, draw_rect, 2, border_radius=16)

        label = self.font.render(self.text, True, text_color)
        surface.blit(label, label.get_rect(center=draw_rect.center))

    def clicked(self, pos):
        return self.rect.collidepoint(pos)


def load_menu_background(size):
    base_dir = os.path.dirname(os.path.abspath(__file__))
    try:
        background_image = pygame.image.load(os.path.join(base_dir, "asaets", "MAIN.jpg")).convert()
    except (pygame.error, OSError):
        fallback_paths = [
            os.path.join(base_dir, "MAIN.jpg"),
            os.path.join(base_dir, "assets", "MAIN.jpg"),
            os.path.join(base_dir, "asaets", "wood2.jpg"),
            os.path.join(base_dir, "assets", "wood2.jpg"),
            os.path.join(base_dir, "wood2.jpg"),
            os.path.join(base_dir, "asaets", "wood.jpg"),
            os.path.join(base_dir, "assets", "wood.jpg"),
            os.path.join(base_dir, "wood.jpg"),
        ]
        background_image = None
        for path in fallback_paths:
            if os.path.exists(path):
                try:
                    background_image = pygame.image.load(path).convert()
                    break
                except (pygame.error, OSError):
                    background_image = None

    if background_image is None:
        bg = pygame.Surface(size)
        for y in range(size[1]):
            t = y / max(size[1] - 1, 1)
            r = int(25 * (1 - t) + 55 * t)
            g = int(35 * (1 - t) + 70 * t)
            b = int(55 * (1 - t) + 95 * t)
            pygame.draw.line(bg, (r, g, b), (0, y), (size[0], y))
        return bg

    return pygame.transform.smoothscale(background_image, size)


def show_main_menu(screen):
    clock = pygame.time.Clock()
    background = load_menu_background((WIDTH, HEIGHT))

    title_font = pygame.font.SysFont("segoeui", 72, bold=True)
    subtitle_font = pygame.font.SysFont("segoeui", 22)
    button_font = pygame.font.SysFont("segoeui", 28, bold=True)

    start_button = Button("Start", (WIDTH // 2, HEIGHT // 2 + 100), (210, 64), button_font)

    while True:
        _ = clock.tick(FPS)
        mouse_pos = pygame.mouse.get_pos()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if start_button.clicked(event.pos):
                    sound_manager.play_sound("button_click", cooldown_ms=120)
                    return "start_game"

        screen.blit(background, (0, 0))

        title = title_font.render("SMART PUZZLE", True, (0, 0, 0))
        screen.blit(title, title.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 28)))

        subtitle = subtitle_font.render("Ready to challenge your mind?", True, (0, 0, 0))
        screen.blit(subtitle, subtitle.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 32)))

        start_button.draw(screen, mouse_pos)

        pygame.display.flip()
