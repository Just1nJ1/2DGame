"""
Game logic module - handles game state, visibility, collision, and shooting
"""
import random
import math
from typing import Dict, List, Set, Tuple, Optional
from dataclasses import dataclass, field
from collections import deque

# Game configuration
GRID_WIDTH = 20
GRID_HEIGHT = 15
CELL_SIZE = 40
GRASS_PROBABILITY = 0.3
ENTITY_RADIUS = CELL_SIZE * 0.4  # Diameter slightly smaller than cell
PLAYER_SPEED = 5
ENEMY_SPEED = 2  # Enemy movement speed (slower than player)
BULLET_SPEED = 15
PLAYER_HEALTH = 100
ENEMY_HEALTH = 50
BULLET_DAMAGE = 25


# Field of view configuration
FOV_ANGLE = math.pi * 2 / 3  # 120 degrees total field of view (60 degrees on each side)

# Enemy behavior configuration
ENEMY_ROTATION_SPEED = 0.05  # Maximum radians per frame enemies can rotate
ENEMY_DETECTION_RANGE = CELL_SIZE * 10  # Maximum range at which enemies detect and follow player
ENEMY_SHOOT_RANGE = CELL_SIZE * 8  # Maximum range at which enemies will shoot


@dataclass
class Entity:
    id: str
    x: float
    y: float
    radius: float
    health: int
    max_health: int
    is_player: bool = False
    view_angle: float = 0.0  # Direction entity is facing (radians, 0 = right, PI/2 = down)
    display_name: str = ""  # Display name for scoreboard
    target_angle: float = 0.0  # Target angle enemy wants to face (for smooth rotation)
    is_tracking: bool = False  # Whether enemy is currently tracking a player
    last_known_player_x: float = 0.0  # Last known player position X
    last_known_player_y: float = 0.0  # Last known player position Y

    def get_occupied_cells(self) -> Set[Tuple[int, int]]:
        """Get all grid cells this entity overlaps with"""
        cells = set()
        # Check all cells that could be touched by the entity
        min_col = max(0, int((self.x - self.radius) / CELL_SIZE))
        max_col = min(GRID_WIDTH - 1, int((self.x + self.radius) / CELL_SIZE))
        min_row = max(0, int((self.y - self.radius) / CELL_SIZE))
        max_row = min(GRID_HEIGHT - 1, int((self.y + self.radius) / CELL_SIZE))

        for row in range(min_row, max_row + 1):
            for col in range(min_col, max_col + 1):
                # Check if circle actually overlaps this cell
                cell_x = col * CELL_SIZE
                cell_y = row * CELL_SIZE
                # Find closest point on cell to circle center
                closest_x = max(cell_x, min(self.x, cell_x + CELL_SIZE))
                closest_y = max(cell_y, min(self.y, cell_y + CELL_SIZE))
                dist = math.sqrt((self.x - closest_x)**2 + (self.y - closest_y)**2)
                if dist <= self.radius:
                    cells.add((col, row))
        return cells


@dataclass
class Bullet:
    id: str
    x: float
    y: float
    dx: float
    dy: float
    owner_id: str
    radius: float = 5

    def update(self) -> bool:
        """Update bullet position, return False if out of bounds"""
        self.x += self.dx
        self.y += self.dy
        return (0 <= self.x <= GRID_WIDTH * CELL_SIZE and
                0 <= self.y <= GRID_HEIGHT * CELL_SIZE)


class GameState:
    def __init__(self):
        self.grid: List[List[bool]] = []  # True = grass
        self.grass_patches: Dict[Tuple[int, int], int] = {}  # cell -> patch_id
        self.entities: Dict[str, Entity] = {}
        self.bullets: List[Bullet] = []
        self.bullet_counter = 0
        self.generate_world()
        self.spawn_enemies(5)

    def generate_world(self):
        """Generate the grid with grass cells"""
        self.grid = []
        for row in range(GRID_HEIGHT):
            grid_row = []
            for col in range(GRID_WIDTH):
                is_grass = random.random() < GRASS_PROBABILITY
                grid_row.append(is_grass)
            self.grid.append(grid_row)
        self._compute_grass_patches()

    def _compute_grass_patches(self):
        """Compute connected grass patches using BFS"""
        self.grass_patches = {}
        patch_id = 0
        visited = set()

        for row in range(GRID_HEIGHT):
            for col in range(GRID_WIDTH):
                if self.grid[row][col] and (col, row) not in visited:
                    # BFS to find all connected grass cells
                    queue = deque([(col, row)])
                    visited.add((col, row))
                    while queue:
                        cx, cy = queue.popleft()
                        self.grass_patches[(cx, cy)] = patch_id
                        # Check 4 neighbors
                        for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                            nx, ny = cx + dx, cy + dy
                            if (0 <= nx < GRID_WIDTH and 0 <= ny < GRID_HEIGHT and
                                (nx, ny) not in visited and self.grid[ny][nx]):
                                visited.add((nx, ny))
                                queue.append((nx, ny))
                    patch_id += 1

    def is_grass_cell(self, col: int, row: int) -> bool:
        """Check if a cell is grass"""
        if 0 <= col < GRID_WIDTH and 0 <= row < GRID_HEIGHT:
            return self.grid[row][col]
        return False

    def entity_in_grass(self, entity: Entity) -> bool:
        """Check if any part of entity overlaps with grass"""
        cells = entity.get_occupied_cells()
        for col, row in cells:
            if self.is_grass_cell(col, row):
                return True
        return False

    def get_entity_grass_patches(self, entity: Entity) -> Set[int]:
        """Get all grass patch IDs that entity overlaps with"""
        patches = set()
        cells = entity.get_occupied_cells()
        for cell in cells:
            if cell in self.grass_patches:
                patches.add(self.grass_patches[cell])
        return patches

    def is_in_field_of_view(self, observer: Entity, target: Entity) -> bool:
        """Check if target is within observer's field of view (120 degrees)"""
        # Calculate angle from observer to target
        dx = target.x - observer.x
        dy = target.y - observer.y

        # If target is at the same position, consider it in FOV
        if dx == 0 and dy == 0:
            return True

        # Calculate angle to target
        angle_to_target = math.atan2(dy, dx)

        # Calculate the angular difference (normalized to -PI to PI)
        angle_diff = angle_to_target - observer.view_angle
        # Normalize to -PI to PI
        while angle_diff > math.pi:
            angle_diff -= 2 * math.pi
        while angle_diff < -math.pi:
            angle_diff += 2 * math.pi

        # Check if within FOV (half of FOV_ANGLE on each side)
        return abs(angle_diff) <= FOV_ANGLE / 2

    def is_line_of_sight_blocked_by_grass(self, observer: Entity, target: Entity, observer_patches: Set[int] = None) -> bool:
        """
        Check if the line of sight from observer to target is completely blocked by grass.
        Uses ray-casting to check if any part of the target can be seen through non-grass cells.
        observer_patches: Set of grass patch IDs the observer is in (can see through their own patch)
        """
        if observer_patches is None:
            observer_patches = self.get_entity_grass_patches(observer)

        # Get the edges of the target entity (check multiple points around its perimeter)
        num_points = 8  # Check 8 points around the target's circumference
        for i in range(num_points):
            angle = (2 * math.pi * i) / num_points
            target_edge_x = target.x + target.radius * math.cos(angle)
            target_edge_y = target.y + target.radius * math.sin(angle)

            # Also check center
            if i == 0:
                points_to_check = [(target.x, target.y), (target_edge_x, target_edge_y)]
            else:
                points_to_check = [(target_edge_x, target_edge_y)]

            for tx, ty in points_to_check:
                if not self._is_ray_blocked_by_grass(observer.x, observer.y, tx, ty, observer_patches):
                    return False  # At least one point is visible

        return True  # All points are blocked

    def _is_ray_blocked_by_grass(self, x1: float, y1: float, x2: float, y2: float, observer_patches: Set[int] = None) -> bool:
        """
        Check if a ray from (x1, y1) to (x2, y2) passes through grass cells.
        Uses Bresenham-like algorithm to check all cells along the ray.
        observer_patches: Set of grass patch IDs the observer is in (can see through their own patch)
        """
        if observer_patches is None:
            observer_patches = set()

        dx = x2 - x1
        dy = y2 - y1
        distance = math.sqrt(dx * dx + dy * dy)

        if distance == 0:
            return False

        # Step size - check points close enough to not miss any cells
        step_size = CELL_SIZE / 3
        num_steps = int(distance / step_size) + 1

        dx_step = dx / num_steps
        dy_step = dy / num_steps

        for step in range(1, num_steps):  # Start from 1 to skip observer position
            check_x = x1 + dx_step * step
            check_y = y1 + dy_step * step

            # Get the cell at this point
            col = int(check_x / CELL_SIZE)
            row = int(check_y / CELL_SIZE)

            # Check if this point is at or very close to the target
            dist_to_target = math.sqrt((check_x - x2)**2 + (check_y - y2)**2)
            if dist_to_target < CELL_SIZE / 2:
                # We're close enough to target, don't count grass the target is in
                break

            if self.is_grass_cell(col, row):
                # Check if this grass cell is in the observer's patch (they can see through it)
                cell_patch_id = self.grass_patches.get((col, row))
                if cell_patch_id is not None and cell_patch_id in observer_patches:
                    # Observer can see through their own grass patch
                    continue
                return True  # Ray is blocked by grass not in observer's patch

        return False  # Ray is not blocked

    def can_see(self, observer: Entity, target: Entity) -> bool:
        """Check if observer can see target based on FOV and grass stealth rules"""
        # First check if target is within field of view
        if not self.is_in_field_of_view(observer, target):
            return False

        observer_in_grass = self.entity_in_grass(observer)
        target_in_grass = self.entity_in_grass(target)

        # Get the grass patches both entities are in
        observer_patches = self.get_entity_grass_patches(observer)
        target_patches = self.get_entity_grass_patches(target)

        # If both are in the same grass patch, they can always see each other
        if observer_patches & target_patches:  # Set intersection
            return True

        # If target is not in grass, check if line of sight is blocked by grass
        if not target_in_grass:
            # Even if target is not in grass, grass between them can block view
            # But if observer is in grass, they can see out through their own grass patch
            if self.is_line_of_sight_blocked_by_grass(observer, target, observer_patches):
                return False
            return True

        # Target is in grass but observer is not in the same grass patch - target is invisible
        return False

    def spawn_player(self, player_id: str, display_name: str = "") -> Entity:
        """Spawn or respawn the player"""
        # Find a non-grass spawn point
        spawn_x = CELL_SIZE * 2
        spawn_y = CELL_SIZE * 2
        player = Entity(
            id=player_id,
            x=spawn_x,
            y=spawn_y,
            radius=ENTITY_RADIUS,
            health=PLAYER_HEALTH,
            max_health=PLAYER_HEALTH,
            is_player=True,
            display_name=display_name or player_id
        )
        self.entities[player_id] = player
        return player

    def spawn_enemies(self, count: int):
        """Spawn AI enemies"""
        for i in range(count):
            # Random position, avoiding edges
            spawn_x = random.randint(3, GRID_WIDTH - 3) * CELL_SIZE + CELL_SIZE / 2
            spawn_y = random.randint(3, GRID_HEIGHT - 3) * CELL_SIZE + CELL_SIZE / 2
            # Random initial facing angle
            initial_angle = random.uniform(-math.pi, math.pi)
            enemy = Entity(
                id=f"enemy_{i}",
                x=spawn_x,
                y=spawn_y,
                radius=ENTITY_RADIUS,
                health=ENEMY_HEALTH,
                max_health=ENEMY_HEALTH,
                is_player=False,
                view_angle=initial_angle,
                display_name=f"Enemy {i + 1}"
            )
            self.entities[enemy.id] = enemy

    def move_entity(self, entity_id: str, dx: float, dy: float) -> bool:
        """Move an entity, respecting bounds"""
        if entity_id not in self.entities:
            return False

        entity = self.entities[entity_id]

        # Dead entities cannot move
        if entity.health <= 0:
            return False

        new_x = entity.x + dx * PLAYER_SPEED
        new_y = entity.y + dy * PLAYER_SPEED

        # Clamp to world bounds
        new_x = max(entity.radius, min(GRID_WIDTH * CELL_SIZE - entity.radius, new_x))
        new_y = max(entity.radius, min(GRID_HEIGHT * CELL_SIZE - entity.radius, new_y))

        entity.x = new_x
        entity.y = new_y
        return True

    def set_entity_view_angle(self, entity_id: str, angle: float) -> bool:
        """Set the viewing angle for an entity (used for player mouse following)"""
        if entity_id not in self.entities:
            return False
        self.entities[entity_id].view_angle = angle
        return True

    def rotate_entity_toward_bullet(self, entity: Entity, bullet: Bullet):
        """Rotate entity to face the direction the bullet came from"""
        # Calculate the direction the bullet came from
        bullet_source_angle = math.atan2(-bullet.dy, -bullet.dx)
        entity.target_angle = bullet_source_angle
        entity.is_tracking = True  # Start tracking when hit

    def rotate_entity_toward_angle(self, entity: Entity, target_angle: float) -> bool:
        """
        Gradually rotate entity toward target angle with speed limit.
        Returns True if entity is facing close to the target angle.
        """
        # Calculate the angle difference (normalized to -PI to PI)
        angle_diff = target_angle - entity.view_angle
        while angle_diff > math.pi:
            angle_diff -= 2 * math.pi
        while angle_diff < -math.pi:
            angle_diff += 2 * math.pi

        # Apply rotation speed limit
        if abs(angle_diff) <= ENEMY_ROTATION_SPEED:
            entity.view_angle = target_angle
            return True
        elif angle_diff > 0:
            entity.view_angle += ENEMY_ROTATION_SPEED
        else:
            entity.view_angle -= ENEMY_ROTATION_SPEED

        # Normalize view angle to -PI to PI
        while entity.view_angle > math.pi:
            entity.view_angle -= 2 * math.pi
        while entity.view_angle < -math.pi:
            entity.view_angle += 2 * math.pi

        return abs(angle_diff) <= ENEMY_ROTATION_SPEED * 2  # Close enough to target

    def move_entity_toward(self, entity: Entity, target_x: float, target_y: float, speed: float) -> bool:
        """
        Move entity toward a target position.
        Returns True if entity reached the target.
        """
        dx = target_x - entity.x
        dy = target_y - entity.y
        dist = math.sqrt(dx * dx + dy * dy)

        if dist <= speed:
            return True

        # Normalize and apply speed
        dx = (dx / dist) * speed
        dy = (dy / dist) * speed

        # Calculate new position
        new_x = entity.x + dx
        new_y = entity.y + dy

        # Clamp to world bounds
        new_x = max(entity.radius, min(GRID_WIDTH * CELL_SIZE - entity.radius, new_x))
        new_y = max(entity.radius, min(GRID_HEIGHT * CELL_SIZE - entity.radius, new_y))

        entity.x = new_x
        entity.y = new_y
        return False

    def shoot(self, shooter_id: str, target_x: float, target_y: float) -> Optional[str]:
        """Create a bullet from shooter toward target position"""
        if shooter_id not in self.entities:
            return None

        shooter = self.entities[shooter_id]

        # Calculate direction
        dx = target_x - shooter.x
        dy = target_y - shooter.y
        dist = math.sqrt(dx * dx + dy * dy)
        if dist == 0:
            return None

        dx /= dist
        dy /= dist

        self.bullet_counter += 1
        bullet_id = f"bullet_{self.bullet_counter}"
        bullet = Bullet(
            id=bullet_id,
            x=shooter.x + dx * (shooter.radius + 5),
            y=shooter.y + dy * (shooter.radius + 5),
            dx=dx * BULLET_SPEED,
            dy=dy * BULLET_SPEED,
            owner_id=shooter_id
        )
        self.bullets.append(bullet)
        return bullet_id

    def update(self) -> Dict:
        """Update game state, return events that occurred"""
        events = {"hits": [], "kills": [], "bullets_removed": []}

        # Update bullets
        bullets_to_remove = []
        for bullet in self.bullets:
            if not bullet.update():
                bullets_to_remove.append(bullet)
                events["bullets_removed"].append(bullet.id)
                continue

            # Check collision with entities
            for entity_id, entity in list(self.entities.items()):
                if entity_id == bullet.owner_id:
                    continue

                # Bullets can hit any entity, even those hidden in grass
                # (bullets don't care about visibility - they hit what they hit)
                dist = math.sqrt((bullet.x - entity.x)**2 + (bullet.y - entity.y)**2)
                if dist <= entity.radius + bullet.radius:
                    entity.health -= BULLET_DAMAGE
                    events["hits"].append({"entity_id": entity_id, "damage": BULLET_DAMAGE})
                    bullets_to_remove.append(bullet)
                    events["bullets_removed"].append(bullet.id)

                    # Rotate enemy toward the bullet's incoming direction when hit
                    if not entity.is_player:
                        self.rotate_entity_toward_bullet(entity, bullet)

                    if entity.health <= 0:
                        events["kills"].append(entity_id)
                        # Remove dead entity (both player and enemy)
                        del self.entities[entity_id]
                    break

        for bullet in bullets_to_remove:
            if bullet in self.bullets:
                self.bullets.remove(bullet)

        # AI shooting logic
        self._ai_update(events)

        return events

    def _ai_update(self, events: Dict):
        """AI behavior: track, follow, and shoot at visible targets"""
        # Find all players
        players = [entity for entity in self.entities.values() if entity.is_player]

        if not players:
            return

        for entity in list(self.entities.values()):
            if entity.is_player:
                continue

            # Find the closest visible player
            closest_player = None
            closest_dist = float('inf')

            for player in players:
                dist = math.sqrt((entity.x - player.x)**2 + (entity.y - player.y)**2)
                if dist < closest_dist and dist <= ENEMY_DETECTION_RANGE:
                    # Check if this player is visible
                    if self.can_see(entity, player):
                        closest_player = player
                        closest_dist = dist

            if closest_player:
                # Player is visible - update tracking and last known position
                entity.is_tracking = True
                entity.last_known_player_x = closest_player.x
                entity.last_known_player_y = closest_player.y

                # Calculate angle to player
                angle_to_player = math.atan2(
                    closest_player.y - entity.y,
                    closest_player.x - entity.x
                )
                entity.target_angle = angle_to_player

                # Rotate toward player with speed limit
                facing_player = self.rotate_entity_toward_angle(entity, angle_to_player)

                # If within shoot range and roughly facing player, shoot
                if closest_dist <= ENEMY_SHOOT_RANGE and facing_player:
                    # Random chance to shoot (to avoid constant shooting)
                    if random.random() < 0.03:  # 3% chance per frame
                        self.shoot(entity.id, closest_player.x, closest_player.y)

                # Move toward player if they're further than optimal shooting distance
                optimal_distance = CELL_SIZE * 4  # Stay at this distance
                if closest_dist > optimal_distance:
                    self.move_entity_toward(entity, closest_player.x, closest_player.y, ENEMY_SPEED)

            elif entity.is_tracking:
                # Player was being tracked but is no longer visible
                # Continue moving toward last known position
                dist_to_last_known = math.sqrt(
                    (entity.x - entity.last_known_player_x)**2 +
                    (entity.y - entity.last_known_player_y)**2
                )

                if dist_to_last_known > CELL_SIZE:
                    # Calculate angle to last known position
                    angle_to_target = math.atan2(
                        entity.last_known_player_y - entity.y,
                        entity.last_known_player_x - entity.x
                    )
                    entity.target_angle = angle_to_target
                    self.rotate_entity_toward_angle(entity, angle_to_target)
                    self.move_entity_toward(entity, entity.last_known_player_x, entity.last_known_player_y, ENEMY_SPEED)
                else:
                    # Reached last known position, stop tracking
                    entity.is_tracking = False
            else:
                # Not tracking anyone - idle rotation toward target angle
                self.rotate_entity_toward_angle(entity, entity.target_angle)

    def get_state_for_client(self, player_id: str) -> Dict:
        """Get game state from perspective of a player"""
        player = self.entities.get(player_id)
        player_dead = player is None  # Player is dead if not in entities

        entities_data = []
        scoreboard = []

        for entity_id, entity in self.entities.items():
            visible = True
            if player and entity_id != player_id:
                visible = self.can_see(player, entity)

            entities_data.append({
                "id": entity.id,
                "x": entity.x,
                "y": entity.y,
                "radius": entity.radius,
                "health": entity.health,
                "max_health": entity.max_health,
                "is_player": entity.is_player,
                "visible": visible,
                "view_angle": entity.view_angle,
                "display_name": entity.display_name
            })

            # Add to scoreboard
            scoreboard.append({
                "id": entity.id,
                "name": entity.display_name,
                "health": entity.health,
                "max_health": entity.max_health,
                "is_player": entity.is_player,
                "alive": entity.health > 0
            })

        # Sort scoreboard: players first, then enemies
        scoreboard.sort(key=lambda x: (not x["is_player"], x["name"]))

        bullets_data = []
        for bullet in self.bullets:
            bullets_data.append({
                "id": bullet.id,
                "x": bullet.x,
                "y": bullet.y,
                "radius": bullet.radius,
                "owner_id": bullet.owner_id
            })

        grid_data = []
        for row in range(GRID_HEIGHT):
            grid_row = []
            for col in range(GRID_WIDTH):
                grid_row.append(1 if self.grid[row][col] else 0)
            grid_data.append(grid_row)

        # Get connected grass patches for the player (for transparency rendering)
        player_grass_patches = []
        if player:
            player_patch_ids = self.get_entity_grass_patches(player)
            # Collect all cells belonging to player's grass patches
            for cell, patch_id in self.grass_patches.items():
                if patch_id in player_patch_ids:
                    player_grass_patches.append(list(cell))  # [col, row]

        return {
            "grid": grid_data,
            "grid_width": GRID_WIDTH,
            "grid_height": GRID_HEIGHT,
            "cell_size": CELL_SIZE,
            "entities": entities_data,
            "bullets": bullets_data,
            "player_id": player_id,
            "player_dead": player_dead,
            "scoreboard": scoreboard,
            "player_grass_patches": player_grass_patches  # Cells to render as transparent
        }
