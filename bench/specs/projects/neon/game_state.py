#!/usr/bin/env python3
"""Game state machine for Neon Chomp."""

from enum import Enum


class GameState(Enum):
    """Game states."""
    TITLE = "title"
    READY = "ready"
    PLAY = "play"
    PAUSED = "paused"
    DYING = "dying"
    LEVEL_CLEAR = "level_clear"
    GAME_OVER = "game_over"


class Phase(Enum):
    """Phase states for scatter/chase."""
    SCATTER = "scatter"
    CHASE = "chase"
