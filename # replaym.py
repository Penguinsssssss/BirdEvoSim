# replaym

import argparse
import colorsys
import json
import math
import re
from pathlib import Path

import pygame

DEFAULT_BOARDX = 64  # Fallback for older replays without bmxbmy
DEFAULT_BOARDY = 64
SQUARE_SIZE = 40
SCREEN_SIZE = (1280, 720)
BACKGROUND = (13, 17, 24)
GRID_COLOR = (42, 52, 61)
TEXT_COLOR = (230, 237, 245)
ACCENT = (105, 208, 173)
GOAL_COLOR = (255, 191, 35)  # Golden destination tile
INITIAL_ZOOM = 0.19
MIN_ZOOM = 0.035
MAX_ZOOM = 12.0



def replay_files(folder):
    """Return {(generation, moon): path} for both supported folder layouts.

    New: root/0/moon0.bird, root/0/moon1.bird, root/0/moon12.bird, ...
    Old: root/0.bird, root/1.bird, ...
    """
    folder = Path(folder).expanduser().resolve()
    found = {}
    if not folder.is_dir():
        return found
    for path in folder.glob('*.bird'):
        if path.stem.isdecimal():
            found[(int(path.stem), None)] = path.resolve()
    for generation_folder in folder.iterdir():
        if not generation_folder.is_dir() or not generation_folder.name.isdecimal():
            continue
        for path in generation_folder.glob('moon*.bird'):
            match = re.fullmatch(r'moon(\d+)', path.stem)
            if match and path.is_file():
                found[(int(generation_folder.name), int(match.group(1)))] = path.resolve()
    return dict(sorted(found.items(), key=lambda item: (item[0][0], -1 if item[0][1] is None else item[0][1])))


def discover_root(path):
    """Identify the root folder even when opened on an individual moon file."""
    path = Path(path).expanduser().resolve()
    if path.is_dir():
        return path
    if re.fullmatch(r'moon\d+', path.stem) and path.parent.name.isdecimal():
        return path.parent.parent
    return path.parent


def first_replay(catalog):
    return next(iter(catalog.values()), None)


def choose_folder(initial=None):
    """Ask the user for a replay folder, with a Windows-native dialog."""
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        selected = filedialog.askdirectory(
            title='Select replay folder (generation/moonN.bird or N.bird)',
            initialdir=str(initial or Path.cwd()),
            mustexist=True,
        )
        return Path(selected) if selected else None
    finally:
        root.destroy()


def bird_color(bird_id):
    """Stable, distinguishable color for a bird across all replay frames."""
    hue = (int(bird_id) * 137.507764) % 360
    r, g, b = colorsys.hsv_to_rgb(hue / 360, 0.70, 0.95)
    return (round(r * 255), round(g * 255), round(b * 255))


class Replay:
    def __init__(self, path):
        self.path = Path(path).expanduser().resolve()
        with self.path.open('r', encoding='utf-8') as file:
            data = json.load(file)

        self.simulation = data.get('simulation', self.path.parent.name)
        self.generation = data.get('generation', self.path.parent.name if self.path.parent.name.isdecimal() else self.path.stem)
        moon_match = re.fullmatch(r'moon(\d+)', self.path.stem)
        self.moon = int(moon_match.group(1)) if moon_match else None
        bounds = data.get('bmxbmy', [DEFAULT_BOARDX, DEFAULT_BOARDY])
        if not isinstance(bounds, (list, tuple)) or len(bounds) != 2:
            raise ValueError('bmxbmy must contain [width, height]')
        self.boardx, self.boardy = int(bounds[0]), int(bounds[1])
        if self.boardx <= 0 or self.boardy <= 0:
            raise ValueError(f'Invalid board dimensions: {bounds}')
        self.max_x, self.max_y = self.boardx - 1, self.boardy - 1
        # Optional target coordinates in the replay metadata.
        # The root keys take precedence; also accept environment metadata.
        environment = data.get('environment')
        environment = environment if isinstance(environment, dict) else {}
        goal_x = data.get('endposx', environment.get('endposx'))
        goal_y = data.get('endposy', environment.get('endposy'))
        self.goal_pos = None
        if goal_x is not None and goal_y is not None:
            try:
                gx, gy = int(goal_x), int(goal_y)
                if 0 <= gx < self.boardx and 0 <= gy < self.boardy:
                    self.goal_pos = (gx, gy)
            except (TypeError, ValueError, OverflowError):
                pass
        birds = data.get('birds', [])
        self.ids = [int(bird['id']) for bird in birds]
        self.id_to_index = {bid: index for index, bid in enumerate(self.ids)}
        self.colors = [bird_color(bid) for bid in self.ids]

        positions = [
            (max(0, min(self.max_x, int(bird['spos'][0]))),
             max(0, min(self.max_y, int(bird['spos'][1]))))
            for bird in birds
        ]
        self.frames = [positions]

        timeline = data.get('birdtimeline', {})
        # JSON keys are strings; sort numerically, not alphabetically.
        steps = sorted(
            ((int(key[4:]), moves) for key, moves in timeline.items()
             if key.startswith('time') and key[4:].isdigit()),
            key=lambda pair: pair[0],
        )
        if steps:
            # Each timeN represents a move from state N to N+1.
            last_step = steps[-1][0]
            moves_at_step = dict(steps)
            for t in range(last_step + 1):
                # A bird absent from this step stays in its previous position.
                updated = list(positions)
                for bird_id, delta in moves_at_step.get(t, {}).items():
                    index = self.id_to_index.get(int(bird_id))
                    if index is None:
                        continue
                    x, y = positions[index]
                    nx, ny = x + int(delta[0]), y + int(delta[1])
                    # Match Creature.move(): clamp each axis independently.
                    updated[index] = (max(0, min(self.max_x, nx)),
                                      max(0, min(self.max_y, ny)))
                positions = updated
                self.frames.append(positions)

        self.max_time = len(self.frames) - 1

        # sound is stored as {"0": grid, "1": grid, ...}, where
        # grid[x][y] is the RGB color of the square at (x, y).
        # Older replay files may not have a sound field.
        self.sound = data.get('sound', {})
        self._sound_surfaces = {}
        self.sound_times = sorted(int(key) for key in self.sound if str(key).isdigit())

    def sound_surface(self, frame):
        """Return a tile-sized RGB surface for the sound at this replay frame.

        The sound recorded at second N corresponds to the N -> N+1 tick.
        For the final position frame, keep the last recorded sound snapshot.
        """
        if not self.sound_times:
            return None

        # Frame 0 uses sound 0, frame 1 uses sound 1, etc.
        tick = min(max(0, int(frame)), self.sound_times[-1])
        if str(tick) not in self.sound:
            # Handle a replay with sparse sound timestamps.
            import bisect
            i = bisect.bisect_right(self.sound_times, tick) - 1
            tick = self.sound_times[max(0, i)]
        if tick in self._sound_surfaces:
            return self._sound_surfaces[tick]

        grid = self.sound[str(tick)]
        surface = pygame.Surface((self.boardx, self.boardy))
        surface.fill(BACKGROUND)
        # The recorder uses sound[x][y], not sound[y][x].
        for x in range(min(len(grid), self.boardx)):
            column = grid[x]
            for y in range(min(len(column), self.boardy)):
                rgb = column[y]
                if isinstance(rgb, (list, tuple)) and len(rgb) >= 3:
                    surface.set_at((x, y), tuple(max(0, min(255, int(v))) for v in rgb[:3]))
        self._sound_surfaces[tick] = surface
        return surface

    def at(self, frame):
        return self.frames[max(0, min(self.max_time, frame))]


class Viewer:
    def __init__(self, screen, replay):
        self.screen = screen
        self.replay = replay
        self.folder = discover_root(replay.path)
        self.catalog = replay_files(self.folder)
        self.font = pygame.font.SysFont('consolas', 17)
        self.small_font = pygame.font.SysFont('consolas', 14)
        self.zoom = INITIAL_ZOOM
        self.cpos = [0, 0]
        self.reset_camera()
        self.time = 0.0
        self.playing = True
        self.speed = 10.0  # Simulation steps/second.
        self.dragging_timeline = False
        self.show_grid = True
        self.show_help = True
        self.dragging_camera = False

    def reset_camera(self):
        """Center and fit the currently loaded replay board."""
        self.cpos = [self.replay.boardx * SQUARE_SIZE / 2,
                     self.replay.boardy * SQUARE_SIZE / 2]
        width, height = self.screen.get_size()
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, min(
            (width - 90) / (self.replay.boardx * SQUARE_SIZE),
            (height - 210) / (self.replay.boardy * SQUARE_SIZE))))

    @property
    def frame(self):
        return min(self.replay.max_time, max(0, int(self.time)))

    def camera_to(self, x, y):
        width, height = self.screen.get_size()
        return (width / 2 + (x * SQUARE_SIZE - self.cpos[0]) * self.zoom,
                height / 2 + (y * SQUARE_SIZE - self.cpos[1]) * self.zoom)

    def mouse_to_world(self, mouse):
        width, height = self.screen.get_size()
        return (self.cpos[0] + (mouse[0] - width / 2) / self.zoom,
                self.cpos[1] + (mouse[1] - height / 2) / self.zoom)

    def zoom_by(self, factor, mouse):
        old_world = self.mouse_to_world(mouse)
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, self.zoom * factor))
        width, height = self.screen.get_size()
        self.cpos[0] = old_world[0] - (mouse[0] - width / 2) / self.zoom
        self.cpos[1] = old_world[1] - (mouse[1] - height / 2) / self.zoom

    def timeline_bounds(self):
        width, height = self.screen.get_size()
        return pygame.Rect(30, height - 53, max(50, width - 60), 16)

    def scrub(self, x):
        bar = self.timeline_bounds()
        fraction = min(1, max(0, (x - bar.x) / bar.width))
        self.time = fraction * self.replay.max_time

    def set_replay(self, path):
        try:
            new_replay = Replay(path)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f'Could not load replay {path}: {exc}')
            return
        old_dimensions = (self.replay.boardx, self.replay.boardy)
        self.replay = new_replay
        self.folder = discover_root(new_replay.path)
        self.catalog = replay_files(self.folder)
        self.time = 0
        self.playing = False
        if old_dimensions != (new_replay.boardx, new_replay.boardy):
            self.reset_camera()
        print(f'Loaded {new_replay.path}: {len(new_replay.ids)} birds, '
              f'{new_replay.max_time} steps, generation {new_replay.generation}, moon {new_replay.moon}')

    def change_generation(self, direction):
        """Keep the same moon when possible while changing generations."""
        gens = sorted({key[0] for key in self.catalog})
        if len(gens) < 2:
            return
        try:
            current = gens.index(int(self.replay.generation))
        except (ValueError, TypeError):
            current = 0
        generation = gens[(current + direction) % len(gens)]
        preferred = (generation, self.replay.moon)
        options = [key for key in self.catalog if key[0] == generation]
        if options:
            self.set_replay(self.catalog[preferred if preferred in self.catalog else options[0]])

    def change_moon(self, direction):
        """Change moon within the current generation."""
        gen = int(self.replay.generation)
        moons = sorted(key for key in self.catalog if key[0] == gen and key[1] is not None)
        if not moons:
            return
        current_key = (gen, self.replay.moon)
        try:
            index = moons.index(current_key)
        except ValueError:
            index = 0
        self.set_replay(self.catalog[moons[(index + direction) % len(moons)]])

    def open_dialog(self):
        try:
            folder = choose_folder(self.folder)
            if folder is None:
                return
            candidates = replay_files(folder)
            if not candidates:
                print(f'No generation replays found in {folder}')
                return
            self.set_replay(first_replay(candidates))
        except Exception as exc:
            print(f'Folder dialog failed: {exc}')

    def top_buttons(self):
        width, _ = self.screen.get_size()
        # Two generation buttons, two moon buttons, and folder picker.
        labels = ('gen_prev', 'gen_next', 'moon_prev', 'moon_next', 'folder')
        sizes = (68, 68, 64, 64, 118)
        gap = 8
        x = width - (sum(sizes) + gap * (len(sizes) - 1)) - 16
        buttons = {}
        for key, size in zip(labels, sizes):
            buttons[key] = pygame.Rect(x, 14, size, 28)
            x += size + gap
        return buttons

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_SPACE:
                self.playing = not self.playing
                if self.time >= self.replay.max_time:
                    self.time = 0
            elif event.key == pygame.K_RIGHT:
                self.time = min(self.replay.max_time, self.frame + 1)
                self.playing = False
            elif event.key == pygame.K_LEFT:
                self.time = max(0, self.frame - 1)
                self.playing = False
            elif event.key == pygame.K_HOME:
                self.time = 0
            elif event.key == pygame.K_END:
                self.time = self.replay.max_time
                self.playing = False
            elif event.key in (pygame.K_EQUALS, pygame.K_KP_PLUS):
                self.speed = min(240, self.speed * 1.5)
            elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                self.speed = max(0.25, self.speed / 1.5)
            elif event.key == pygame.K_LEFTBRACKET:
                self.change_generation(-1)
            elif event.key == pygame.K_RIGHTBRACKET:
                self.change_generation(1)
            elif event.key == pygame.K_COMMA:
                self.change_moon(-1)
            elif event.key in (pygame.K_PERIOD, pygame.K_m):
                self.change_moon(1)
            elif event.key in (pygame.K_o, pygame.K_f):
                self.open_dialog()
            elif event.key == pygame.K_g:
                self.show_grid = not self.show_grid
            elif event.key == pygame.K_h:
                self.show_help = not self.show_help
            elif event.key == pygame.K_r:
                self.reset_camera()

        if event.type == pygame.MOUSEWHEEL:
            self.zoom_by(1.12 ** event.y, pygame.mouse.get_pos())
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                buttons = self.top_buttons()
                if buttons['gen_prev'].collidepoint(event.pos):
                    self.change_generation(-1)
                    return
                if buttons['gen_next'].collidepoint(event.pos):
                    self.change_generation(1)
                    return
                if buttons['moon_prev'].collidepoint(event.pos):
                    self.change_moon(-1)
                    return
                if buttons['moon_next'].collidepoint(event.pos):
                    self.change_moon(1)
                    return
                if buttons['folder'].collidepoint(event.pos):
                    self.open_dialog()
                    return
                if self.timeline_bounds().inflate(0, 22).collidepoint(event.pos):
                    self.dragging_timeline = True
                    self.playing = False
                    self.scrub(event.pos[0])
                else:
                    self.dragging_camera = True
            elif event.button == 2:
                self.dragging_camera = True
        elif event.type == pygame.MOUSEBUTTONUP:
            if event.button == 1:
                self.dragging_timeline = False
                self.dragging_camera = False
            elif event.button == 2:
                self.dragging_camera = False
        elif event.type == pygame.MOUSEMOTION:
            if self.dragging_timeline:
                self.scrub(event.pos[0])
            elif self.dragging_camera:
                self.cpos[0] -= event.rel[0] / self.zoom
                self.cpos[1] -= event.rel[1] / self.zoom

    def update(self, dt):
        if self.playing and self.replay.max_time:
            self.time = min(self.replay.max_time, self.time + dt * self.speed)
            if self.time >= self.replay.max_time:
                self.playing = False

    def board_rect(self):
        """Visible screen-space rectangle occupied by the replay world."""
        x0, y0 = self.camera_to(0, 0)
        x1, y1 = self.camera_to(self.replay.boardx, self.replay.boardy)
        return pygame.Rect(round(x0), round(y0),
                           max(1, round(x1) - round(x0)),
                           max(1, round(y1) - round(y0)))

    def draw_sound(self):
        """Paint the recorded RGB sound map inside the world bounds."""
        sound_surface = self.replay.sound_surface(self.frame)
        if sound_surface is None:
            return
        rect = self.board_rect()
        visible = rect.clip(self.screen.get_rect())
        if visible.width <= 0 or visible.height <= 0:
            return
        # Nearest-neighbor scaling preserves each board cell as a solid square.
        # Blit using the full world's origin so panning doesn't shift the cells.
        scaled = pygame.transform.scale(sound_surface, rect.size)
        self.screen.blit(scaled, visible.topleft,
                         area=pygame.Rect(visible.x - rect.x, visible.y - rect.y,
                                          visible.width, visible.height))

    def draw_grid(self):
        board_rect = self.board_rect()
        visible = board_rect.clip(self.screen.get_rect())
        if visible.width <= 0 or visible.height <= 0:
            return

        # Clip *both* endpoints of grid lines to the actual world boundary.
        old_clip = self.screen.get_clip()
        self.screen.set_clip(visible)
        try:
            if self.show_grid:
                width, height = self.screen.get_size()
                cell = SQUARE_SIZE * self.zoom
                # Skip overly dense grid lines at small zoom levels.
                stride = max(1, math.ceil(12 / cell))
                world_left = self.cpos[0] - width / (2 * self.zoom)
                world_right = self.cpos[0] + width / (2 * self.zoom)
                world_top = self.cpos[1] - height / (2 * self.zoom)
                world_bottom = self.cpos[1] + height / (2 * self.zoom)
                first_x = max(0, math.floor(world_left / SQUARE_SIZE / stride) * stride)
                last_x = min(self.replay.boardx, math.ceil(world_right / SQUARE_SIZE))
                first_y = max(0, math.floor(world_top / SQUARE_SIZE / stride) * stride)
                last_y = min(self.replay.boardy, math.ceil(world_bottom / SQUARE_SIZE))

                for x in sorted(set(range(first_x, last_x + 1, stride)) | {self.replay.boardx}):
                    if x < first_x or x > last_x:
                        continue
                    sx, _ = self.camera_to(x, 0)
                    pygame.draw.line(self.screen, GRID_COLOR,
                                     (round(sx), visible.top), (round(sx), visible.bottom))
                for y in sorted(set(range(first_y, last_y + 1, stride)) | {self.replay.boardy}):
                    if y < first_y or y > last_y:
                        continue
                    _, sy = self.camera_to(0, y)
                    pygame.draw.line(self.screen, GRID_COLOR,
                                     (visible.left, round(sy)), (visible.right, round(sy)))
        finally:
            self.screen.set_clip(old_clip)

        # A subtle world outline remains visible even when the grid is hidden.
        pygame.draw.rect(self.screen, GRID_COLOR, board_rect, width=2)

    def draw_goal(self):
        """Paint the optional destination tile gold, below the birds."""
        if self.replay.goal_pos is None:
            return
        x, y = self.replay.goal_pos
        left, top = self.camera_to(x, y)
        right, bottom = self.camera_to(x + 1, y + 1)
        rect = pygame.Rect(round(left), round(top),
                           max(1, round(right) - round(left)),
                           max(1, round(bottom) - round(top)))
        visible = rect.clip(self.board_rect()).clip(self.screen.get_rect())
        if visible.width and visible.height:
            pygame.draw.rect(self.screen, GOAL_COLOR, visible)

    def draw_birds(self):
        width, height = self.screen.get_size()
        radius = max(2, round(SQUARE_SIZE * self.zoom * 0.35))

        # Draw one bird marker per occupied tile, and count the occupants.
        tiles = {}
        for pos, color in zip(self.replay.at(self.frame), self.replay.colors):
            if pos not in tiles:
                tiles[pos] = [1, color]
            else:
                tiles[pos][0] += 1

        # Font size follows zoom, with limits to keep labels legible.
        font_size = max(10, min(22, round(radius * 1.4)))
        count_font = pygame.font.SysFont('consolas', font_size, bold=True)
        for (x, y), (count, color) in tiles.items():
            sx, sy = self.camera_to(x + 0.5, y + 0.5)
            center = (round(sx), round(sy))
            if not (-radius <= sx <= width + radius and
                    -radius <= sy <= height + radius):
                continue
            pygame.draw.circle(self.screen, color, center, radius)

            if count > 1:
                # Dark outline makes the count readable on every bird color.
                label = count_font.render(str(count), True, (255, 255, 255))
                outline = count_font.render(str(count), True, (8, 12, 18))
                text_rect = label.get_rect(center=center)
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    self.screen.blit(outline, text_rect.move(dx, dy))
                self.screen.blit(label, text_rect)

    def text(self, text, x, y, small=False, color=TEXT_COLOR):
        image = (self.small_font if small else self.font).render(str(text), True, color)
        self.screen.blit(image, (x, y))

    def draw_hud(self):
        width, height = self.screen.get_size()
        pygame.draw.rect(self.screen, (22, 29, 40), (0, 0, width, 78))
        moon_label = f'Moon {self.replay.moon}' if self.replay.moon is not None else 'Legacy replay'
        self.text(f'{self.replay.simulation}  |  Generation {self.replay.generation}  |  {moon_label}', 20, 12)
        self.text(f'{self.replay.path.name}  |  Board {self.replay.boardx}x{self.replay.boardy}  |  {len(self.replay.ids)} birds  |  '
                  f'Tick {self.frame}/{self.replay.max_time}  |  '
                  f'{"PLAY" if self.playing else "PAUSE"}  |  {self.speed:.2f} ticks/s',
                  20, 40, small=True)

        for name, rect in self.top_buttons().items():
            pygame.draw.rect(self.screen, (45, 58, 70), rect, border_radius=5)
            caption = {'gen_prev': '< Gen', 'gen_next': 'Gen >', 'moon_prev': '< Moon', 'moon_next': 'Moon >', 'folder': 'Folder (F)'}[name]
            image = self.small_font.render(caption, True, TEXT_COLOR)
            self.screen.blit(image, image.get_rect(center=rect.center))

        pygame.draw.rect(self.screen, (22, 29, 40), (0, height - 71, width, 71))
        bar = self.timeline_bounds()
        pygame.draw.rect(self.screen, (59, 70, 80), bar, border_radius=6)
        fraction = (self.time / self.replay.max_time) if self.replay.max_time else 0
        fill_width = round(fraction * bar.width)
        if fill_width:
            pygame.draw.rect(self.screen, ACCENT,
                             pygame.Rect(bar.left, bar.top, fill_width, bar.height),
                             border_radius=6)
        handle = (round(bar.left + fraction * bar.width), bar.centery)
        pygame.draw.circle(self.screen, (240, 245, 246), handle, 9)
        self.text('0', bar.left, height - 30, small=True)
        self.text(str(self.replay.max_time), bar.right - 30, height - 30, small=True)

        if self.show_help:
            help_lines = [
                'SPACE play/pause    LEFT/RIGHT step    HOME/END jump',
                '+/- speed    [/] previous/next generation    ,/. previous/next moon',
                'F choose folder    Drag pan    Wheel zoom    R reset camera    G grid    H help',
            ]
            for i, line in enumerate(help_lines):
                self.text(line, 20, 90 + 19 * i, small=True)

    def draw(self):
        self.screen.fill(BACKGROUND)
        self.draw_sound()
        self.draw_goal()
        self.draw_grid()
        self.draw_birds()
        self.draw_hud()
        pygame.display.flip()


def main():
    parser = argparse.ArgumentParser(description='View Bird Evo .bird replay files')
    parser.add_argument('replay', nargs='?', help='Folder of numbered .bird files, or an individual .bird file')
    args = parser.parse_args()

    pygame.init()
    screen = pygame.display.set_mode(SCREEN_SIZE, pygame.RESIZABLE)
    pygame.display.set_caption('Bird Evo - Replay Viewer')
    clock = pygame.time.Clock()

    if args.replay:
        selected = Path(args.replay).expanduser()
        if selected.is_dir():
            candidates = replay_files(selected)
            if not candidates:
                print(f'No replay files in {selected} (expected 0/moonN.bird or 0.bird)')
                pygame.quit()
                return
            path = first_replay(candidates)
        else:
            path = selected
    else:
        folder = choose_folder(Path(__file__).resolve().parent)
        if folder is None:
            pygame.quit()
            return
        candidates = replay_files(folder)
        if not candidates:
            print(f'No replay files in {folder} (expected 0/moonN.bird or 0.bird)')
            pygame.quit()
            return
        path = first_replay(candidates)
    try:
        replay = Replay(path)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'Could not load replay {path}: {exc}')
        pygame.quit()
        return
    viewer = Viewer(screen, replay)
    print(f'Loaded {replay.path} | {len(replay.ids)} birds | {replay.max_time} ticks')

    running = True
    while running:
        dt = min(clock.tick(60) / 1000.0, 0.25)
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            else:
                viewer.handle_event(event)
        viewer.update(dt)
        viewer.draw()
    pygame.quit()


if __name__ == '__main__':
    main()
