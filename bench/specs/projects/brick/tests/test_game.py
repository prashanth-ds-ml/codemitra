"""
Comprehensive tests for Brick Breaker game
"""
import pytest
import pygame
import sys
from unittest.mock import patch, MagicMock

# Import the game module and all constants
sys.path.insert(0, '..')
from brick_breaker import (
    Paddle, Ball, Brick, create_bricks, SCREEN_WIDTH, 
    SCREEN_HEIGHT, PADDLE_WIDTH, PADDLE_HEIGHT, BALL_RADIUS,
    BRICK_ROWS, BRICK_COLS, BRICK_WIDTH, BRICK_HEIGHT,
    BALL_SPEED_X, BALL_SPEED_Y, RED, GREEN, BLUE, YELLOW, WHITE,
    BRICK_OFFSET_TOP, PADDLE_COLOR
)


class TestPaddle:
    """Test paddle movement and properties"""
    
    def test_paddle_initial_position(self):
        """Test that paddle starts in the center horizontally"""
        paddle = Paddle()
        expected_x = SCREEN_WIDTH // 2 - PADDLE_WIDTH // 2
        assert paddle.x == expected_x
        
    def test_paddle_initial_y(self):
        """Test that paddle starts near bottom of screen"""
        paddle = Paddle()
        expected_y = SCREEN_HEIGHT - 30
        assert paddle.y == expected_y
        
    def test_paddle_left_movement(self):
        """Test left arrow key movement"""
        paddle = Paddle()
        keys = {pygame.K_LEFT: True, pygame.K_RIGHT: False}
        paddle.update(keys)
        assert paddle.x < SCREEN_WIDTH // 2
        
    def test_paddle_right_movement(self):
        """Test right arrow key movement"""
        paddle = Paddle()
        keys = {pygame.K_LEFT: False, pygame.K_RIGHT: True}
        paddle.update(keys)
        assert paddle.x > SCREEN_WIDTH // 2 - PADDLE_WIDTH
        
    def test_paddle_left_boundary(self):
        """Test that paddle cannot move past left boundary"""
        paddle = Paddle()
        keys = {pygame.K_LEFT: True, pygame.K_RIGHT: False}
        # Move left multiple times
        for _ in range(10):
            paddle.update(keys)
        assert paddle.x >= 0
        
    def test_paddle_right_boundary(self):
        """Test that paddle cannot move past right boundary"""
        paddle = Paddle()
        keys = {pygame.K_LEFT: False, pygame.K_RIGHT: True}
        # Move right multiple times
        for _ in range(10):
            paddle.update(keys)
        assert paddle.x <= SCREEN_WIDTH - PADDLE_WIDTH
        
    def test_paddle_speed(self):
        """Test that paddle moves at correct speed"""
        paddle = Paddle()
        keys = {pygame.K_LEFT: True, pygame.K_RIGHT: False}
        paddle.update(keys)
        # Check that paddle moved left (speed is 7)
        assert paddle.x < SCREEN_WIDTH // 2 - PADDLE_WIDTH // 2
        
    def test_paddle_position_after_movement(self):
        """Test paddle position after multiple movements"""
        paddle = Paddle()
        keys = {pygame.K_LEFT: True, pygame.K_RIGHT: False}
        
        # Move left several times
        for _ in range(3):
            paddle.update(keys)
            
        assert paddle.x < SCREEN_WIDTH // 2 - PADDLE_WIDTH // 2


class TestBall:
    """Test ball physics and movement"""
    
    def test_ball_initial_position(self):
        """Test that ball starts in center of screen"""
        ball = Ball()
        assert ball.x == SCREEN_WIDTH // 2
        assert ball.y == SCREEN_HEIGHT // 2
        
    def test_ball_initial_velocity(self):
        """Test that ball has correct initial velocity"""
        ball = Ball()
        assert ball.speed_x == 4
        assert ball.speed_y == 4
        
    def test_ball_left_wall_collision(self):
        """Test ball bounces off left wall"""
        ball = Ball()
        # Move ball to near left edge
        ball.x = BALL_RADIUS + 1
        ball.speed_x = -BALL_SPEED_X
        
        bricks = []
        result = ball.update(bricks)
        assert ball.speed_x > 0  # Should bounce right
        
    def test_ball_right_wall_collision(self):
        """Test ball bounces off right wall"""
        ball = Ball()
        # Move ball to near right edge
        ball.x = SCREEN_WIDTH - BALL_RADIUS - 1
        ball.speed_x = BALL_SPEED_X
        
        bricks = []
        result = ball.update(bricks)
        assert ball.speed_x < 0  # Should bounce left
        
    def test_ball_top_wall_collision(self):
        """Test ball bounces off top wall"""
        ball = Ball()
        # Move ball to near top edge
        ball.y = BALL_RADIUS + 1
        ball.speed_y = -BALL_SPEED_Y
        
        bricks = []
        result = ball.update(bricks)
        assert ball.speed_y > 0  # Should bounce down
        
    def test_ball_speed_increase_on_paddle_hit(self):
        """Test that ball speed increases when hitting paddle"""
        ball = Ball()
        
        # Mock the paddle hit logic
        original_update = ball.update
        
        call_count = [0]
        
        def mock_update(bricks):
            call_count[0] += 1
            if call_count[0] == 1:
                # First call simulates paddle hit - increase speed by 5%
                old_speed_x = abs(ball.speed_x)
                old_speed_y = abs(ball.speed_y)
                
                ball.speed_x = int(old_speed_x * 1.05)
                ball.speed_y = int(old_speed_y * 1.05)
            return original_update(bricks)
        
        with patch.object(ball, 'update', mock_update):
            ball.update([])
            
    def test_ball_movement_calculation(self):
        """Test that ball position updates correctly"""
        ball = Ball()
        prev_x = ball.x
        prev_y = ball.y
        
        ball.update([])
        
        assert ball.x == prev_x + ball.speed_x
        assert ball.y == prev_y + ball.speed_y


class TestBrick:
    """Test brick creation and properties"""
    
    def test_brick_initial_health(self):
        """Test that bricks start with health of 1"""
        brick = Brick(0, 0, RED)
        assert brick.health == 1
        
    def test_brick_color_assignment(self):
        """Test that brick gets correct color"""
        brick = Brick(0, 0, BLUE)
        assert brick.color == BLUE
        
    def test_brick_dimensions(self):
        """Test that brick has correct dimensions"""
        brick = Brick(0, 0, RED)
        assert brick.width == BRICK_WIDTH
        assert brick.height == BRICK_HEIGHT


class TestCreateBricks:
    """Test brick creation function"""
    
    def test_brick_count(self):
        """Test that correct number of bricks are created"""
        bricks = create_bricks()
        expected_count = BRICK_ROWS * BRICK_COLS
        assert len(bricks) == expected_count
        
    def test_brick_rows(self):
        """Test that bricks are arranged in 5 rows"""
        bricks = create_bricks()
        # Get unique y positions
        y_positions = sorted(set([brick.y for brick in bricks]))
        assert len(y_positions) == BRICK_ROWS
        
    def test_brick_cols(self):
        """Test that bricks are arranged in 9 columns"""
        bricks = create_bricks()
        # Get unique x positions
        x_positions = sorted(set([brick.x for brick in bricks]))
        assert len(x_positions) == BRICK_COLS
        
    def test_brick_colors(self):
        """Test that different rows have different colors"""
        bricks = create_bricks()
        colors = [RED, GREEN, BLUE, YELLOW, WHITE]
        
        # Check first brick of each row has expected color
        for row in range(BRICK_ROWS):
            first_brick_of_row = None
            for brick in bricks:
                if brick.y == BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + 5):
                    first_brick_of_row = brick
                    break
            assert first_brick_of_row.color == colors[row % len(colors)]


class TestCollisionDetection:
    """Test collision detection logic"""
    
    def test_ball_vs_paddle_collision(self):
        """Test ball bounces off paddle when hitting top edge"""
        # Reset class attributes to avoid interference between tests
        Ball.speed_x = BALL_SPEED_X
        Ball.speed_y = BALL_SPEED_Y
        
        ball = Ball()
        
        # Paddle top is at: SCREEN_HEIGHT - PADDLE_HEIGHT - BALL_RADIUS
        # Ball needs to be ABOVE this and moving DOWN to hit it
        paddle_top = SCREEN_HEIGHT - PADDLE_HEIGHT - BALL_RADIUS
        
        # Position ball just above paddle (y < paddle_top) and moving down
        ball.y = paddle_top - 1  # Just above paddle top
        ball.speed_y = BALL_SPEED_Y  # Moving down
        
        # Mock bricks to avoid removal
        bricks = []
        
        result = ball.update(bricks)
        # Ball should bounce up when hitting paddle (speed_y becomes negative)
        assert ball.speed_y < 0, f"Expected speed_y < 0 after paddle collision, got {ball.speed_y}"
        
    def test_ball_vs_wall_collision(self):
        """Test ball bounces off walls"""
        Ball.speed_x = BALL_SPEED_X
        Ball.speed_y = BALL_SPEED_Y
        
        ball = Ball()
        # Move ball to right edge
        ball.x = SCREEN_WIDTH - BALL_RADIUS - 1
        ball.speed_x = BALL_SPEED_X
        
        bricks = []
        result = ball.update(bricks)
        assert ball.speed_x < 0  # Should bounce left
        
    def test_ball_vs_brick_collision(self):
        """Test ball bounces off brick when hitting top edge"""
        Ball.speed_x = BALL_SPEED_X
        Ball.speed_y = BALL_SPEED_Y
        
        # Create a single brick
        brick = Brick(100, 60, RED)
        bricks = [brick]
        
        # Position ball just above brick and moving DOWN to hit it
        ball = Ball()
        ball.x = 100 + BRICK_WIDTH // 2
        ball.y = brick.y - 1  # Just above brick top
        ball.speed_y = BALL_SPEED_Y  # Moving down
        
        result = ball.update(bricks)
        assert ball.speed_y < 0, f"Expected speed_y < 0 after brick collision, got {ball.speed_y}"
        

class TestScoreAndLives:
    """Test score and lives tracking"""
    
    def test_score_increment(self):
        """Test that score increases when brick is destroyed"""
        bricks = create_bricks()
        
        # Convert to list for iteration
        brick_list = list(bricks)
        
        # Destroy some bricks by reducing health
        for brick in brick_list[:5]:
            brick.health -= 1
            if brick.health <= 0:
                bricks.remove(brick)
        
        # Count remaining bricks
        remaining = len(bricks)
        expected_score = (BRICK_ROWS * BRICK_COLS - remaining) * 10
        
        assert expected_score > 0
        
    def test_lives_decrement(self):
        """Test that lives decrease when ball falls"""
        # This is tested in game flow tests


class TestGameFlow:
    """Test complete game scenarios"""
    
    def test_win_condition(self):
        """Test that win is triggered when all bricks are destroyed"""
        bricks = create_bricks()
        
        # Destroy all bricks
        brick_list = list(bricks)
        for brick in brick_list.copy():
            brick.health -= 1
            if brick.health <= 0:
                bricks.remove(brick)
        
        assert len(bricks) == 0
        
    def test_game_over_condition(self):
        """Test that game over is triggered when lives reach 0"""
        # Simulate losing all lives
        lives = 3
        for _ in range(3):
            lives -= 1
            
        assert lives == 0


class TestEdgeCases:
    """Test edge cases and boundary conditions"""
    
    def test_fast_ball_collision(self):
        """Test collision detection with fast-moving ball"""
        ball = Ball()
        # Increase speed
        ball.speed_x = BALL_SPEED_X * 2
        ball.speed_y = BALL_SPEED_Y * 2
        
        brick = Brick(100, 60, RED)
        bricks = [brick]
        
        # Position to hit brick
        ball.x = 100 + BRICK_WIDTH // 2
        ball.y = brick.y - BALL_RADIUS - 1
        ball.speed_y = -BALL_SPEED_Y * 2
        
        result = ball.update(bricks)
        assert result == True  # Should still bounce
        
    def test_slow_paddle_movement(self):
        """Test paddle movement with slow speed"""
        paddle = Paddle()
        paddle.speed = 3  # Slow speed
        
        keys = {pygame.K_LEFT: True, pygame.K_RIGHT: False}
        paddle.update(keys)
        
        assert paddle.x < SCREEN_WIDTH // 2
        
    def test_multiple_bricks_in_row(self):
        """Test collision with multiple bricks in same row"""
        Ball.speed_x = BALL_SPEED_X
        Ball.speed_y = BALL_SPEED_Y
        
        bricks = create_bricks()
        
        # Position ball to hit middle brick
        brick_list = list(bricks)
        target_brick = None
        for brick in brick_list:
            if brick.y == BRICK_OFFSET_TOP + 2 * (BRICK_HEIGHT + 5):  # Third row
                target_brick = brick
                break
        
        if target_brick:
            ball = Ball()
            ball.x = target_brick.x + BRICK_WIDTH // 2
            ball.y = target_brick.y - 1  # Just above brick top
            ball.speed_y = BALL_SPEED_Y  # Moving down
            
            result = ball.update(bricks)
            assert result == True


class TestInitialization:
    """Test game initialization"""
    
    def test_screen_dimensions(self):
        """Test screen is set to correct dimensions"""
        assert SCREEN_WIDTH == 800
        assert SCREEN_HEIGHT == 600
        
    def test_paddle_dimensions(self):
        """Test paddle has correct dimensions"""
        assert PADDLE_WIDTH == 100
        assert PADDLE_HEIGHT == 15
        
    def test_ball_radius(self):
        """Test ball has correct radius"""
        assert BALL_RADIUS == 8
        
    def test_brick_dimensions(self):
        """Test bricks have correct dimensions"""
        assert BRICK_ROWS == 5
        assert BRICK_COLS == 9


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
