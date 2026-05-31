import sys

import pygame

import main_menu
import round1
import sound_manager


WIDTH, HEIGHT = 930, 720


def run_game():
    pygame.init()
    sound_manager.load_sounds_once()
    while True:
        sound_manager.start_background_music()
        screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("SMART PUZZLE")

        action = main_menu.show_main_menu(screen)
        if action == "start_game":
            try:
                round1.main()
            except SystemExit:
                pass


if __name__ == "__main__":
    try:
        run_game()
    except KeyboardInterrupt:
        pygame.quit()
        sys.exit()
