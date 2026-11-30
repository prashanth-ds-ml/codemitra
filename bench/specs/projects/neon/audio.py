#!/usr/bin/env python3
"""Procedural audio engine for Neon Chomp."""

import math
import array


class AudioEngine:
    """Procedural audio - no external assets needed."""
    
    def __init__(self):
        self.muted = False
        self._initialized = False
    
    def init(self, sample_rate: int = 48000):
        """Initialize audio system."""
        try:
            import pygame
            pygame.mixer.init(sample_rate=sample_rate)
            self._initialized = True
        except Exception:
            pass
    
    def play_tone(self, freq: float, duration: float, wave_type: str = 'sine', 
                  volume: float = 0.3) -> bool:
        """Generate and play a simple tone."""
        if not self._initialized or self.muted:
            return False
        
        try:
            sample_rate = pygame.mixer.get_init()
            if sample_rate == 0:
                return False
            
            duration_samples = int(sample_rate * duration)
            if duration_samples <= 0:
                return False
            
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
            
            sound = pygame.mixer.Sound(buffer=bytes(samples))
            sound.set_volume(volume)
            sound.play()
            return True
            
        except Exception:
            return False
    
    def play_chomp_a(self):
        """Play chomp sound A (falling triangle)."""
        if not self._initialized or self.muted:
            return False
        return self.play_tone(800, 0.1, 'triangle', 0.2)
    
    def play_chomp_b(self):
        """Play chomp sound B (rising triangle)."""
        if not self._initialized or self.muted:
            return False
        return self.play_tone(400, 0.1, 'triangle', 0.2)
    
    def play_power(self):
        """Play power orb sound (rising square sweep)."""
        if not self._initialized or self.muted:
            return False
        
        # Rising sweep from low to high frequency
        sounds = []
        for freq in [150, 300, 600, 1200]:
            sound = self.play_tone(freq, 0.1, 'square', 0.3)
            if sound:
                sounds.append(sound)
        
        return len(sounds) > 0
    
    def play_capture(self):
        """Play capture sound (two-step rising blip)."""
        if not self._initialized or self.muted:
            return False
        
        # Two rising notes
        return (self.play_tone(600, 0.15, 'square', 0.4) and 
                self.play_tone(800, 0.15, 'square', 0.4))
    
    def play_gem(self):
        """Play gem sound (two bright notes)."""
        if not self._initialized or self.muted:
            return False
        return (self.play_tone(880, 0.2, 'sine', 0.3) and 
                self.play_tone(1100, 0.2, 'sine', 0.3))
    
    def play_death(self):
        """Play death sound (long falling triangle sweep)."""
        if not self._initialized or self.muted:
            return False
        
        # Falling sweep from high to low
        sounds = []
        for freq in [600, 450, 300, 150]:
            sound = self.play_tone(freq, 0.3, 'triangle', 0.4)
            if sound:
                sounds.append(sound)
        
        return len(sounds) > 0
    
    def play_start(self):
        """Play start sound (4-note rising arpeggio)."""
        if not self._initialized or self.muted:
            return False
        
        notes = [261.63, 329.63, 392.00, 523.25]  # C4, E4, G4, C5
        sounds = []
        for freq in notes:
            sound = self.play_tone(freq, 0.2, 'sine', 0.3)
            if sound:
                sounds.append(sound)
        
        return len(sounds) > 0
    
    def play_level_clear(self):
        """Play level clear sound (5-note rising arpeggio)."""
        if not self._initialized or self.muted:
            return False
        
        notes = [261.63, 329.63, 392.00, 523.25, 659.25]  # C4 to E5
        sounds = []
        for freq in notes:
            sound = self.play_tone(freq, 0.2, 'sine', 0.3)
            if sound:
                sounds.append(sound)
        
        return len(sounds) > 0
    
    def play_game_over(self):
        """Play game over sound (3 falling notes)."""
        if not self._initialized or self.muted:
            return False
        
        notes = [523.25, 440.00, 392.00]  # C5, G4, G4
        sounds = []
        for freq in notes:
            sound = self.play_tone(freq, 0.3, 'triangle', 0.3)
            if sound:
                sounds.append(sound)
        
        return len(sounds) > 0
    
    def play_menu(self):
        """Play menu blip."""
        if not self._initialized or self.muted:
            return False
        return self.play_tone(800, 0.1, 'sine', 0.2)


# Global audio instance
audio = AudioEngine()
