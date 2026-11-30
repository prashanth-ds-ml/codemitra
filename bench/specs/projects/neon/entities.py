#!/usr/bin/env python3
"""Player, Drone and Spark entities for Neon Chomp."""

import math
import random
from typing import List, Tuple, Optional


class Player:
    """The player orb."""
    
    def __init__(self, maze, level: int = 1):
        self.maze = maze
        self.level = level
        self.speed = 6.6
        self.buffered_direction = (0, 0)
        self.facing = (-1, 0)
        
        px, py = maze.player_start
        self.x = float(px)
        self.y = float(py)
        
        if py > 0:
            self.direction_x, self.direction_y = (0, -1)
            self.buffered_direction = (0, -1)
        
        # Attach player to maze so drones can find it
        self.maze.player = self
    
    def handle_input(self, keys):
        """Handle keyboard input for movement."""
        up = keys[273] or keys[87]
        down = keys[274] or keys[83]
        left = keys[275] or keys[65]
        right = keys[276] or keys[68]
        
        if up:
            self.buffered_direction = (0, -1)
        elif down:
            self.buffered_direction = (0, 1)
        elif left:
            self.buffered_direction = (-1, 0)
        elif right:
            self.buffered_direction = (1, 0)
        
        if self.direction_x == 0 and self.direction_y == 0:
            if self.buffered_direction != (0, 0):
                self.direction_x, self.direction_y = self.buffered_direction
                self.buffered_direction = (0, 0)
        elif (self.direction_x == -self.buffered_direction[0] and 
              self.direction_y == -self.buffered_direction[1]):
            self.direction_x, self.direction_y = self.buffered_direction
            self.buffered_direction = (0, 0)
    
    def update(self):
        """Update player position."""
        if not self.maze:
            return
        
        self.x += self.direction_x * self.speed / 60.0
        self.y += self.direction_y * self.speed / 60.0
        
        wrapped_x = int(self.x) % self.maze.width
        if wrapped_x < 0:
            wrapped_x = self.maze.width - 1
        
        tx, ty = int(self.x), int(self.y)
        
        if self.buffered_direction != (0, 0):
            nx, ny = tx + self.buffered_direction[0], ty + self.buffered_direction[1]
            
            if not self.maze.is_wall(nx, ny) and \
               not (self.maze.is_door(nx, ny) and self.direction_y != -1):
                self.direction_x, self.direction_y = self.buffered_direction
                self.buffered_direction = (0, 0)
        
        pellet_value, power_orb = self.maze.eat_collectible(
            int(self.x), int(self.y))
        
        if pellet_value > 0:
            pass
    
    def draw(self, screen, shake_x: int = 0, shake_y: int = 0):
        """Draw the player orb."""
        import pygame
        
        px = int(shake_x + self.x * 28 + 14)
        py = int(shake_y + self.y * 28 + 14)
        
        pygame.draw.circle(screen, (0, 255, 0), (px, py), 12)
        
        pulse = math.sin(pygame.time.get_ticks() / 200.0) * 2
        ring_radius = 14 + int(pulse)
        pygame.draw.circle(screen, (0, 200, 0), (px, py), ring_radius, 2)
        
        eye_offset = 4
        if self.direction_x < 0:
            eyes = [(px - eye_offset, py - 6), (px - eye_offset, py + 6)]
        elif self.direction_x > 0:
            eyes = [(px + eye_offset, py - 6), (px + eye_offset, py + 6)]
        else:
            if self.direction_y < 0:
                eyes = [(px - 6, py - eye_offset), (px + 6, py - eye_offset)]
            else:
                eyes = [(px - 6, py + eye_offset), (px + 6, py + eye_offset)]
        
        for ex, ey in eyes:
            pygame.draw.circle(screen, (255, 255, 255), (ex, ey), 3)


class Drone:
    """Drone enemy."""
    
    def __init__(self, drone_type: str, maze, level: int = 1, index: int = 0):
        self.maze = maze
        self.level = level
        self.index = index
        
        self.drone_type = drone_type
        self.color = {
            'ember': (255, 100, 50),
            'orchid': (200, 100, 255),
            'azure': (50, 200, 200),
            'citrus': (255, 255, 100)
        }[drone_type]
        
        self.base_speed = 5.9
        self.speed = self._calculate_speed()
        
        self.target_x: float = 0
        self.target_y: float = 0
        
        self.in_house = False
        self.house_timer = 0.0
        self.released = False
        
        if drone_type == 'ember':
            self.x = float(10)
            self.y = float(6)
            self.direction_x, self.direction_y = -1, 0
            # Ember targets player immediately (player position will be set in update)
            self.target_x, self.target_y = 0.0, 0.0
        else:
            self.x = float(10)
            self.y = float(8)
            self.in_house = True
            self.house_timer = {
                'orchid': 2.0,
                'azure': 4.5,
                'citrus': 7.5
            }[drone_type] - (level - 1) * 0.35
            
            self.scatter_corner = {
                'orchid': (1, 1),
                'azure': (19, 20),
                'citrus': (1, 20)
            }[drone_type]
        
        self.frightened = False
        self.frightened_timer = 0.0
        self.captured = False
        
        # Set initial target based on current player position if available
        if hasattr(self.maze, 'player') and self.maze.player is not None:
            if self.drone_type == 'ember':
                self.target_x, self.target_y = self.maze.player.x, self.maze.player.y
            elif self.drone_type == 'orchid':
                px, py = int(self.maze.player.x), int(self.maze.player.y)
                if self.maze.player.direction_y != 0:
                    self.target_x, self.target_y = px, py + 4 * self.maze.player.direction_y
                else:
                    self.target_x, self.target_y = px + 4 * self.maze.player.direction_x, py
            elif self.drone_type == 'azure':
                self.target_x, self.target_y = self.maze.player.x, self.maze.player.y
            elif self.drone_type == 'citrus':
                # Citrus targets scatter corner initially, then switches to player when close
                self.target_x, self.target_y = self.scatter_corner[0], self.scatter_corner[1]
    
    def _calculate_speed(self):
        """Calculate current speed based on level."""
        base_speed = self.base_speed + (self.level - 1) * 0.18
        return min(base_speed, 6.9)
    
    def update(self):
        """Update drone position and behavior."""
        if not self.maze:
            return
        
        if self.in_house:
            self.house_timer -= 1 / 60.0
            if self.house_timer <= 0:
                self.released = True
                self.in_house = False
                self.frightened = False
                self.captured = False
        
        if self.frightened:
            self.speed = 3.6
            if random.random() < 0.3:
                possible_dirs = [(-1, 0), (1, 0), (0, -1), (0, 1)]
                valid_dirs = []
                tx, ty = int(self.x), int(self.y)
                for dx, dy in possible_dirs:
                    nx, ny = tx + dx, ty + dy
                    if not self.maze.is_wall(nx, ny):
                        valid_dirs.append((dx, dy))
                if valid_dirs:
                    self.direction_x, self.direction_y = random.choice(valid_dirs)
            
            if not self.captured:
                player_tile = (int(self.x), int(self.y))
                if abs(player_tile[0] - self.maze.player.x) < 0.5 and \
                   abs(player_tile[1] - self.maze.player.y) < 0.5:
                    pass
        
        else:
            # Safety check: player must exist before drones can target it
            if not hasattr(self.maze, 'player') or self.maze.player is None:
                return
            
            self.speed = self._calculate_speed()
            
            if not self.released and not self.frightened:
                pass
            
            tx, ty = int(self.x), int(self.y)
            
            if self.drone_type == 'ember':
                self.target_x, self.target_y = self.maze.player.x, self.maze.player.y
            elif self.drone_type == 'orchid':
                px, py = int(self.maze.player.x), int(self.maze.player.y)
                if self.maze.player.direction_y != 0:
                    self.target_x, self.target_y = px, py + 4 * self.maze.player.direction_y
                else:
                    self.target_x, self.target_y = px + 4 * self.maze.player.direction_x, py
            elif self.drone_type == 'azure':
                self.target_x, self.target_y = self.maze.player.x, self.maze.player.y
            elif self.drone_type == 'citrus':
                dx = self.x - self.maze.player.x
                dy = self.y - self.maze.player.y
                dist = math.sqrt(dx * dx + dy * dy)
                if dist > 8:
                    self.target_x, self.target_y = self.maze.player.x, self.maze.player.y
                else:
                    self.target_x, self.target_y = self.scatter_corner[0], self.scatter_corner[1]
            
            self._move_towards_target()
    
    def _move_towards_target(self):
        """Move towards target using simple direction selection."""
        tx, ty = int(round(self.x)), int(round(self.y))
        
        possible_dirs = []
        for dx, dy in [(-1, 0), (0, -1), (1, 0), (0, 1)]:
            nx, ny = tx + dx, ty + dy
            if not self.maze.is_wall(nx, ny):
                possible_dirs.append((dx, dy))
        
        if possible_dirs:
            best_dir = None
            best_dist = float('inf')
            
            for dx, dy in possible_dirs:
                nx, ny = tx + dx, ty + dy
                dist = math.sqrt((nx - self.target_x)**2 + (ny - self.target_y)**2)
                if dist < best_dist:
                    best_dist = dist
                    best_dir = (dx, dy)
            
            if best_dir:
                self.direction_x, self.direction_y = best_dir
    
    def draw(self, screen, shake_x: int = 0, shake_y: int = 0):
        """Draw the drone."""
        import pygame
        
        px = int(shake_x + self.x * 28)
        py = int(shake_y + self.y * 28)
        
        color = self.color if not self.frightened else (200, 100, 255)
        pygame.draw.polygon(screen, color, [
            (px + 14, py),
            (px + 10, py - 8),
            (px + 24, py - 8)
        ])
        
        pygame.draw.line(screen, (150, 100, 150), 
                        (px + 14, py), (px + 14, py - 12), 2)
        
        visor_color = (30, 30, 40)
        if self.frightened:
            pygame.draw.line(screen, visor_color, 
                           (px + 8, py - 4), (px + 20, py + 4), 2)
            pygame.draw.line(screen, visor_color, 
                           (px + 20, py - 4), (px + 8, py + 4), 2)
        else:
            pygame.draw.rect(screen, visor_color, 
                           (px + 10, py - 3, 8, 6))
        
        scan_offset = math.sin(pygame.time.get_ticks() / 100.0) * 2
        pygame.draw.line(screen, (255, 255, 255),
                        (px + 14, py - 3 + scan_offset), 
                        (px + 14, py + 3 - scan_offset), 1)


class Spark:
    """Captured drone spark."""
    
    def __init__(self, x: float, y: float, target_x: float, target_y: float):
        self.x = x
        self.y = y
        self.target_x = target_x
        self.target_y = target_y
        self.speed = 11.5
    
    def update(self):
        """Move spark towards house."""
        dx = self.target_x - self.x
        dy = self.target_y - self.y
        
        dist = math.sqrt(dx * dx + dy * dy)
        
        if dist > 0.1:
            self.x += (dx / dist) * self.speed / 60.0
            self.y += (dy / dist) * self.speed / 60.0
    
    def draw(self, screen, shake_x: int = 0, shake_y: int = 0):
        """Draw the spark."""
        import pygame
        
        px = int(shake_x + self.x * 28 + 14)
        py = int(shake_y + self.y * 28 + 14)
        
        pygame.draw.circle(screen, (255, 255, 0), (px, py), 4)
