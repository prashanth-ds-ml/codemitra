#!/usr/bin/env python3
"""Neon Chomp - A neon maze-chase arcade game."""

import os
import sys
import json
import random
import math
from pathlib import Path
from typing import Optional, Tuple, List, Set

# Try to import pygame, handle missing gracefully
try:
    import pygame
    from pygame.locals import KMOD_CTRL, KMOD_ALT, KEYDOWN, KEYUP, QUIT, K_ESCAPE, K_RETURN, K_p, K_m, K_f
    PYGAME_AVAILABLE = True
except ImportError:
    PYGAME_AVAILABLE = False

# Import our modules
from maze import Maze
from entities import Player, Drone, Spark
from game_state import GameState


class AudioEngine:
    """Procedural audio engine - no external assets needed."""
    
    def __init__(self):
        self.muted = False
        self._initialized = False
    
    def init(self, sample_rate: int = 48000):
        """Initialize audio system."""
        if not PYGAME_AVAILABLE:
            return
        
        try:
            pygame.mixer.init(sample_rate=sample_rate)
            self._initialized = True
        except Exception:
            # Audio device unavailable - run silently
            pass
    
    def play_tone(self, freq: float, duration: float, wave_type: str = 'sine', 
                  volume: float = 0.3) -> Optional[pygame.mixer.Sound]:
        """Generate and play a simple tone."""
        if not self._initialized or self.muted:
            return None
        
        try:
            # Create sound data
            sample_rate = pygame.mixer.get_init()
            if sample_rate == 0:
                return None
            
            duration_samples = int(sample_rate * duration)
            if duration_samples <= 0:
                return None
            
            # Generate waveform samples
            import array
            samples = array.array('h')
            
            for i in range(duration_samples):
                t = i / sample_rate
                if wave_type == 'sine':
                    sample = int(32767 * volume * math.sin(2 * math.pi * freq * t))
                elif wave_type == 'square':
                    sample = int(32767 * volume * (1 if math.sin(2 * math.pi * freq * t) >= 0 else -1))
                elif wave_type == 'sawtooth':
                    sample = int(32767 * volume * (-2 * (t % 1) + 1))
                elif wave_type == 'triangle':
                    sample = int(32767 * volume * (2 * math.floor((t * freq) % 1) - 1))
                else:
                    sample = 0
                
                samples.append(sample)
            
            # Create sound object
            sound = pygame.mixer.Sound(buffer=bytes(samples))
            sound.set_volume(volume)
            sound.play()
            return sound
            
        except Exception:
            return None
    
    def stop_all(self):
        """Stop all playing sounds."""
        if PYGAME_AVAILABLE:
            pygame.mixer.stop()


class NeonChompGame:
    """Main game class."""
    
    def __init__(self):
        self.audio = AudioEngine()
        self.maze: Optional[Maze] = None
        self.player: Optional[Player] = None
        self.drones: List[Drone] = []
        self.sparks: List[Spark] = []
        self.state = GameState.TITLE
        
        # Game settings
        self.screen_width = 588
        self.screen_height = 732
        self.tile_size = 28
        self.clock = None
        self.running = False
        
        # Score and lives
        self.score = 0
        self.lives = 3
        self.high_score = 0
        self.level = 1
        
        # Power-up state
        self.power_timer: Optional[float] = None
        self.frightened_drones: Set[Drone] = set()
        self.combo_counter = 0
        
        # Screen effects
        self.shake_offset_x = 0
        self.shake_offset_y = 0
        self.freeze_frame = False
        self.freeze_timer = 0.0
        
        # Phase system
        self.phase_time: float = 0.0
        self.phase_duration_scatter = 7.0
        self.phase_duration_chase = 20.0
        self.current_phase = 'scatter'
        
        # Bonus gem state
        self.bonus_gem_active = False
        self.bonus_gem_timer = 0.0
        
        # Initialize pygame if available
        if PYGAME_AVAILABLE:
            pygame.init()
            self.screen = pygame.display.set_mode((self.screen_width, self.screen_height), pygame.NOFRAME)
            pygame.display.set_caption("NEON CHOMP")
            self.clock = pygame.time.Clock()
            
            # Try to initialize audio
            self.audio.init()
    
    def start_game(self):
        """Start a new game from title screen."""
        self.state = GameState.READY
        self._reset_game()
        
        # Wait for READY state to complete (2 seconds)
        ready_start = pygame.time.get_ticks() / 1000.0
        
        while self.state == GameState.READY:
            self._update()
            
            if pygame.time.get_ticks() / 1000.0 - ready_start >= 2.0:
                self.state = GameState.PLAY
    
    def _reset_game(self):
        """Reset game to initial state."""
        self.score = 0
        self.lives = 3
        self.level = 1
        self.power_timer = None
        self.frightened_drones = set()
        self.combo_counter = 0
        self.shake_offset_x = 0
        self.shake_offset_y = 0
        self.freeze_frame = False
        self.freeze_timer = 0.0
        self.phase_time = 0.0
        self.current_phase = 'scatter'
        self.bonus_gem_active = False
        
        # Create new maze and entities
        self.maze = Maze(self.level)
        self.player = Player(self.maze, self.level)
        
        # Create drones
        drone_types = ['ember', 'orchid', 'azure', 'citrus']
        for i, dt in enumerate(drone_types):
            drone = Drone(dt, self.maze, self.level, i)
            self.drones.append(drone)
        
        self.sparks = []
    
    def _update(self):
        """Main update loop."""
        if not PYGAME_AVAILABLE:
            return
        
        # Handle events
        for event in pygame.event.get():
            if event.type == QUIT:
                self.running = False
                return
            
            elif event.type == KEYDOWN:
                if event.key == K_ESCAPE and self.state == GameState.TITLE:
                    self.running = False
                elif event.key == K_RETURN or event.key == K_m:
                    pass  # Handle in input processing
                elif event.key == K_p:
                    self._toggle_pause()
                elif event.key == K_f:
                    self._toggle_fullscreen()
                else:
                    # Direct key press handling for movement (works even without focus)
                    if event.key in (pygame.K_UP, pygame.K_w):
                        self.player.buffered_direction = (0, -1)
                    elif event.key in (pygame.K_DOWN, pygame.K_s):
                        self.player.buffered_direction = (0, 1)
                    elif event.key in (pygame.K_LEFT, pygame.K_a):
                        self.player.buffered_direction = (-1, 0)
                    elif event.key in (pygame.K_RIGHT, pygame.K_d):
                        self.player.buffered_direction = (1, 0)
            
            elif event.type == KEYUP:
                if event.key == K_RETURN or event.key == K_m:
                    pass  # Handle in input processing
        
        # Process key states for movement
        keys = pygame.key.get_pressed()
        self.player.handle_input(keys)
        
        # Update phase timer
        self._update_phase()
        
        # Update entities
        self._update_entities()
        
        # Update power timer if active
        if self.power_timer is not None:
            self.power_timer -= 1 / 60.0
            if self.power_timer <= 0:
                self.frightened_drones = set()
                self.power_timer = None
        
        # Check for level clear
        if self.maze and self.maze.is_cleared():
            self._level_clear()
        
        # Update freeze frame
        if self.freeze_frame:
            self.freeze_timer -= 1 / 60.0
            if self.freeze_timer <= 0:
                self.freeze_frame = False
        
        # Check for game over
        if self.lives <= 0 and self.state == GameState.PLAY:
            self._game_over()
    
    def _update_phase(self):
        """Update phase timer."""
        # Phase durations based on level
        scatter_duration = max(7.0 - (self.level - 1) * 2.5, 5.0)
        chase_duration = 20.0
        
        if self.current_phase == 'scatter':
            self.phase_duration = scatter_duration
        else:
            self.phase_duration = chase_duration
        
        # Update phase time
        self.phase_time += 1 / 60.0
        
        # Check for phase change
        if self.phase_time >= self.phase_duration:
            self.current_phase = 'chase' if self.current_phase == 'scatter' else 'scatter'
            self.phase_time = 0.0
    
    def _update_entities(self):
        """Update all game entities."""
        if not self.maze or not self.player:
            return
        
        # Update player
        self.player.update()
        
        # Update drones
        for drone in self.drones:
            drone.update()
        
        # Update sparks
        for spark in self.sparks:
            spark.update()
    
    def _level_clear(self):
        """Handle level completion."""
        self.level += 1
        self._reset_game()
        self.state = GameState.LEVEL_CLEAR
        
        # Flash screen and wait
        flash_start = pygame.time.get_ticks() / 1000.0
        
        while self.state == GameState.LEVEL_CLEAR:
            self._update()
            
            if pygame.time.get_ticks() / 1000.0 - flash_start >= 2.2:
                self.state = GameState.READY
    
    def _game_over(self):
        """Handle game over."""
        # Save high score
        self._save_high_score()
        
        self.state = GameState.GAME_OVER
        
        # Wait for Game Over screen (0.8s input lock)
        go_start = pygame.time.get_ticks() / 1000.0
        
        while self.state == GameState.GAME_OVER:
            self._update()
            
            if pygame.time.get_ticks() / 1000.0 - go_start >= 3.0:
                self.state = GameState.TITLE
    
    def _toggle_pause(self):
        """Toggle pause state."""
        if self.state == GameState.PLAY:
            self.state = GameState.PAUSED
        elif self.state == GameState.PAUSED:
            self.state = GameState.PLAY
    
    def _toggle_fullscreen(self):
        """Toggle fullscreen mode."""
        # Toggle between windowed and fullscreen
        current_surface = pygame.display.get_surface()
        if current_surface.get_flags() & pygame.FULLSCREEN:
            pygame.display.set_mode((self.screen_width, self.screen_height))
        else:
            pygame.display.set_mode((self.screen_width, self.screen_height), 
                                   pygame.FULLSCREEN)
    
    def _save_high_score(self):
        """Save high score to file."""
        try:
            home_dir = Path.home()
            score_file = home_dir / "neon_chomp_scores.json"
            
            # Load existing scores or create new dict
            if score_file.exists():
                with open(score_file, 'r') as f:
                    scores = json.load(f)
            else:
                scores = {}
            
            # Update high score
            scores['high_score'] = max(scores.get('high_score', 0), self.score)
            
            # Save back
            with open(score_file, 'w') as f:
                json.dump(scores, f)
                
        except Exception:
            # File operations failed - continue without saving
            pass
    
    def _draw(self):
        """Draw current game state."""
        if not PYGAME_AVAILABLE or not self.screen:
            return
        
        # Clear screen
        self.screen.fill((10, 15, 30))  # Dark navy background
        
        # Apply screen shake
        shake_x = int(self.shake_offset_x)
        shake_y = int(self.shake_offset_y)
        
        if self.freeze_frame:
            # Draw frozen frame (entities at last positions)
            pass
        
        # Draw maze
        if self.maze:
            self.maze.draw(self.screen, shake_x, shake_y)
        
        # Draw entities
        if self.player and not self.freeze_frame:
            self.player.draw(self.screen, shake_x, shake_y)
        
        for drone in self.drones:
            drone.draw(self.screen, shake_x, shake_y)
        
        for spark in self.sparks:
            spark.draw(self.screen, shake_x, shake_y)
        
        # Draw HUD
        self._draw_hud()
        
        # Draw overlays
        self._draw_overlay()
        
        pygame.display.flip()
    
    def _draw_hud(self):
        """Draw heads-up display."""
        if not PYGAME_AVAILABLE:
            return
        
        font = pygame.font.Font(None, 36)
        
        # Score (top left)
        score_text = font.render(f"{self.score:06d}", True, (255, 255, 255))
        self.screen.blit(score_text, (10, 10))
        
        # High score (top centre)
        high_score_text = font.render(f"{self.high_score:06d}", True, (255, 215, 0))
        self.screen.blit(high_score_text, (self.screen_width // 2 - 80, 10))
        
        # Level (top right)
        level_text = font.render(f"{self.level:02d}", True, (255, 255, 255))
        self.screen.blit(level_text, (self.screen_width - 60, 10))
        
        # Lives (bottom left)
        life_x = 10
        for i in range(self.lives):
            orb = font.render("o", True, (0, 255, 0))
            self.screen.blit(orb, (life_x + i * 30, self.screen_height - 40))
        
        # Power-up timer bar (bottom centre)
        if self.power_timer is not None:
            bar_width = 100
            bar_height = 10
            progress = min(1.0, 1.0 - self.power_timer / 7.0)
            x = self.screen_width // 2 - bar_width // 2
            y = self.screen_height - 30
            
            # Background
            pygame.draw.rect(self.screen, (50, 50, 80), (x, y, bar_width, bar_height))
            # Progress
            progress_x = x + int(bar_width * progress)
            pygame.draw.rect(self.screen, (255, 215, 0), (progress_x, y, bar_width - progress_x, bar_height))
        
        # Sound status (bottom right)
        sound_text = font.render("M: sound", True, (255, 255, 255)) if not self.audio.muted else font.render("MUTED", True, (100, 100, 100))
        self.screen.blit(sound_text, (self.screen_width - 100, self.screen_height - 30))
    
    def _draw_overlay(self):
        """Draw state overlays."""
        if not PYGAME_AVAILABLE:
            return
        
        font = pygame.font.Font(None, 48)
        
        if self.state == GameState.READY:
            text = font.render("READY!", True, (0, 255, 255))
            text_rect = text.get_rect(center=(self.screen_width // 2, self.screen_height // 2 - 30))
            self.screen.blit(text, text_rect)
        
        elif self.state == GameState.PAUSED:
            text = font.render("PAUSED", True, (255, 255, 255))
            text_rect = text.get_rect(center=(self.screen_width // 2, self.screen_height // 2 - 30))
            self.screen.blit(text, text_rect)
            
            small_text = font.render("press P to resume", True, (150, 150, 150))
            self.screen.blit(small_text, (self.screen_width // 2 - 90, self.screen_height // 2 + 20))
        
        elif self.state == GameState.LEVEL_CLEAR:
            text = font.render("LEVEL CLEAR", True, (255, 215, 0))
            text_rect = text.get_rect(center=(self.screen_width // 2, self.screen_height // 2 - 30))
            self.screen.blit(text, text_rect)
        
        elif self.state == GameState.GAME_OVER:
            text = font.render("GAME OVER", True, (255, 100, 100))
            text_rect = text.get_rect(center=(self.screen_width // 2, self.screen_height // 2 - 30))
            self.screen.blit(text, text_rect)
            
            score_text = font.render(f"Score: {self.score}", True, (255, 255, 255))
            self.screen.blit(score_text, (self.screen_width // 2 - 60, self.screen_height // 2 + 30))
    
    def run(self):
        """Main game loop."""
        if not PYGAME_AVAILABLE:
            print("Pygame not available. Please install with: pip install pygame")
            return
        
        self.running = True
        self.start_game()
        
        while self.running:
            self._update()
            self._draw()
            self.clock.tick(60)  # Target 60 FPS
        
        pygame.quit()


def main():
    """Entry point."""
    game = NeonChompGame()
    game.run()


if __name__ == "__main__":
    main()
