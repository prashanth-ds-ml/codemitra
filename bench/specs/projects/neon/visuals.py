#!/usr/bin/env python3
"""Visual effects for Neon Chomp."""

import math
import random
from typing import List, Tuple, Optional


class VisualEffects:
    """Handle visual effects like glow, scanlines, particles."""
    
    def __init__(self):
        self.particles: List[dict] = []
        self.floating_text: List[dict] = []
        self.scanline_active = True
    
    def add_particle(self, x: float, y: float, color: Tuple[int, int, int], 
                     size: int = 2, life: float = 0.5):
        """Add a particle puff."""
        self.particles.append({
            'x': x,
            'y': y,
            'color': color,
            'size': size,
            'life': life,
            'alpha': 1.0
        })
    
    def add_floating_text(self, text: str, x: int, y: int, 
                         color: Tuple[int, int, int], duration: float = 0.9):
        """Add floating text that rises and fades."""
        self.floating_text.append({
            'text': text,
            'x': x,
            'y': y,
            'color': color,
            'duration': duration,
            'alpha': 1.0,
            'velocity_y': -50  # pixels per second upward
        })
    
    def update(self):
        """Update particles and floating text."""
        # Update particles
        for particle in self.particles[:]:
            particle['life'] -= 1 / 60.0
            particle['alpha'] = particle['life'] / 0.5
            particle['size'] *= 0.95  # Shrink with friction
            
            if particle['life'] <= 0:
                self.particles.remove(particle)
        
        # Update floating text
        for ft in self.floating_text[:]:
            ft['y'] += ft['velocity_y'] / 60.0
            ft['duration'] -= 1 / 60.0
            ft['alpha'] = ft['duration'] / 0.9
            
            if ft['duration'] <= 0:
                self.floating_text.remove(ft)
    
    def draw(self, screen):
        """Draw all effects."""
        import pygame
        
        # Draw particles
        for particle in self.particles:
            alpha = int(255 * particle['alpha'])
            if alpha > 0:
                color_with_alpha = (particle['color'][0], particle['color'][1], 
                                   particle['color'][2], alpha)
                pygame.draw.circle(screen, color_with_alpha, 
                                  (int(particle['x']), int(particle['y'])), 
                                  particle['size'])
        
        # Draw floating text
        for ft in self.floating_text:
            alpha = int(255 * ft['alpha'])
            if alpha > 0:
                font = pygame.font.Font(None, 36)
                text_surface = font.render(ft['text'], True, ft['color'])
                
                # Create surface with alpha
                color_with_alpha = (ft['color'][0], ft['color'][1], 
                                   ft['color'][2], alpha)
                text_surface.set_colorkey((0, 0, 0))
                
                screen.blit(text_surface, (ft['x'], int(ft['y'])))
    
    def pellet_puff(self, x: float, y: float):
        """Create particle puff for pellet collection."""
        colors = [(255, 150, 50), (255, 200, 100), (255, 180, 80)]
        color = random.choice(colors)
        self.add_particle(x, y, color, size=3, life=0.3)
    
    def power_burst(self, x: float, y: float):
        """Create large white burst for power orb."""
        colors = [(255, 255, 255), (240, 240, 240), (230, 230, 230)]
        for color in colors:
            self.add_particle(x, y, color, size=random.randint(4, 8), life=0.6)
    
    def capture_burst(self, x: float, y: float, color: Tuple[int, int, int]):
        """Create colored burst for drone capture."""
        colors = [color] * 12
        for c in colors:
            self.add_particle(x, y, c, size=random.randint(3, 6), life=0.5)
    
    def gem_burst(self, x: float, y: float):
        """Create pink burst for bonus gem."""
        colors = [(255, 100, 200), (240, 80, 180), (230, 60, 160)]
        for color in colors:
            self.add_particle(x, y, color, size=random.randint(4, 7), life=0.5)
    
    def death_ring(self, x: float, y: float):
        """Create expanding ring for player death."""
        self.add_particle(x, y, (255, 255, 255), size=10, life=1.7)


def draw_scanline(screen, height: int = 732):
    """Draw scanline overlay."""
    import pygame
    
    # Create scanline pattern
    for y in range(0, height, 4):
        alpha = 30
        color_with_alpha = (0, 0, 0, alpha)
        pygame.draw.line(screen, color_with_alpha, 
                        (0, y), (588, y))


def draw_glow_rect(screen, x: int, y: int, width: int, height: int, 
                   color: Tuple[int, int, int], glow_intensity: float = 1.0):
    """Draw a rectangle with neon glow."""
    import pygame
    
    # Outer glow
    glow_color = tuple(int(c * glow_intensity) for c in color)
    pygame.draw.rect(screen, glow_color, (x - 2, y - 2, width + 4, height + 4), 2)
    
    # Inner rect
    pygame.draw.rect(screen, color, (x, y, width, height))


def draw_glow_circle(screen, x: int, y: int, radius: int, 
                     color: Tuple[int, int, int], glow_intensity: float = 1.0):
    """Draw a circle with neon glow."""
    import pygame
    
    # Outer glow
    glow_color = tuple(int(c * glow_intensity) for c in color)
    pygame.draw.circle(screen, glow_color, (x, y), radius + 4, 2)
    
    # Inner circle
    pygame.draw.circle(screen, color, (x, y), radius)


def draw_glow_text(screen, text: str, x: int, y: int, 
                   color: Tuple[int, int, int], glow_intensity: float = 1.0):
    """Draw text with glow effect."""
    import pygame
    
    font = pygame.font.Font(None, 36)
    
    # Glow outline
    glow_color = tuple(int(c * glow_intensity) for c in color)
    text_surface = font.render(text, True, glow_color)
    screen.blit(text_surface, (x - 2, y - 2))
    
    # Main text
    text_surface = font.render(text, True, color)
    screen.blit(text_surface, (x, y))


# Export for testing
__all__ = ['VisualEffects', 'draw_scanline', 'draw_glow_rect', 
           'draw_glow_circle', 'draw_glow_text']
