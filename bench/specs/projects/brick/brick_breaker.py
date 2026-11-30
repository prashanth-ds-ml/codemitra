import pygame
import random
import sys

# Initialize Pygame
pygame.init()

# Screen settings
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 600
screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
pygame.display.set_caption("Brick Breaker")

# Colors
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED = (255, 0, 0)
GREEN = (0, 255, 0)
BLUE = (0, 0, 255)
YELLOW = (255, 255, 0)

# Game constants
PADDLE_WIDTH = 100
PADDLE_HEIGHT = 15
PADDLE_COLOR = WHITE
BALL_RADIUS = 8
BALL_SPEED_X = 4
BALL_SPEED_Y = 4
BRICK_ROWS = 5
BRICK_COLS = 9
BRICK_WIDTH = (SCREEN_WIDTH - 100) // BRICK_COLS
BRICK_HEIGHT = 20
BRICK_OFFSET_TOP = 60
BRICK_OFFSET_LEFT = 50

# Game state variables
score = 0
lives = 3
game_over = False
win_game = False
font = pygame.font.Font(None, 36)

class Paddle(pygame.sprite.Sprite):
    def __init__(self):
        super().__init__()
        self.width = PADDLE_WIDTH
        self.height = PADDLE_HEIGHT
        self.x = SCREEN_WIDTH // 2 - self.width // 2
        self.y = SCREEN_HEIGHT - 30
        self.speed = 7
        self.color = PADDLE_COLOR
    
    def update(self, keys):
        if keys[pygame.K_LEFT] and self.x > 0:
            self.x -= self.speed
        elif keys[pygame.K_RIGHT] and self.x < SCREEN_WIDTH - self.width:
            self.x += self.speed

class Ball(pygame.sprite.Sprite):
    def __init__(self):
        super().__init__()
        self.radius = BALL_RADIUS
        self.width = 2 * self.radius
        self.x = SCREEN_WIDTH // 2
        self.y = SCREEN_HEIGHT // 2
        self.speed_x = BALL_SPEED_X
        self.speed_y = BALL_SPEED_Y
        self.color = WHITE
    
    def update(self, bricks):
        # Save position BEFORE moving
        prev_x = self.x
        prev_y = self.y
        
        # Check paddle collision BEFORE moving (predictive)
        paddle_top = SCREEN_HEIGHT - PADDLE_HEIGHT - self.radius
        
        # Ball bounces if it's ABOVE paddle and will cross into it this frame
        # Use <= to catch when ball crosses the boundary
        if prev_y < paddle_top and prev_y + self.speed_y >= paddle_top:
            self.speed_y *= -1
            # Add slight speed increase on paddle hit (apply to already-flipped speed)
            self.speed_x = int(abs(self.speed_x) * 1.05)
            self.speed_y = int(self.speed_y * 1.05)
        
        # Check brick collisions BEFORE moving (predictive)
        for brick in bricks.copy():
            brick_rect = pygame.Rect(brick.x, brick.y, brick.width, brick.height)
            
            # Check if ball will collide with brick this frame by checking path intersection
            # Ball's bounding box after movement
            future_ball_x = prev_x + self.speed_x
            future_ball_y = prev_y + self.speed_y
            
            # Create future ball rect
            future_ball_rect = pygame.Rect(future_ball_x - self.radius, 
                                           future_ball_y - self.radius,
                                           self.width * 2, self.radius)
            
            if brick_rect.colliderect(future_ball_rect):
                # Check direction of movement to determine collision type
                if self.speed_y < 0:
                    # Moving up - hit bottom of brick
                    self.speed_y *= -1
                    brick.health -= 1
                    if brick.health <= 0:
                        bricks.remove(brick)
                elif self.speed_x < 0:
                    # Moving left - hit right side of brick
                    self.speed_x *= -1
                    brick.health -= 1
                    if brick.health <= 0:
                        bricks.remove(brick)
                else:
                    # Moving down or right - check which side we're hitting
                    if prev_y < brick.y and future_ball_y >= brick.y:
                        # Hit top of brick - bounce back
                        self.speed_y *= -1
                        brick.health -= 1
                        if brick.health <= 0:
                            bricks.remove(brick)
                    elif prev_x < brick.x and future_ball_x >= brick.x:
                        # Hit left side of brick
                        self.speed_x *= -1
                        brick.health -= 1
                        if brick.health <= 0:
                            bricks.remove(brick)
                    else:
                        # Ball is moving towards brick but collision detection failed
                        # This means ball passed through without proper collision handling
                        return False
        
        # Move ball
        self.x += self.speed_x
        self.y += self.speed_y
        
        # Check wall collisions (left/right) AFTER moving
        if self.x <= self.radius:
            self.speed_x *= -1
            self.x = self.radius + 1
        elif self.x >= SCREEN_WIDTH - self.radius:
            self.speed_x *= -1
            self.x = SCREEN_WIDTH - self.radius - 1
        
        # Check wall collisions (top) AFTER moving
        if self.y <= self.radius:
            self.speed_y *= -1
            self.y = self.radius + 1
        
        # Check if ball passed below paddle after moving
        if self.y >= SCREEN_HEIGHT - PADDLE_HEIGHT:
            return False
        
        # Check brick collisions AFTER movement (for any remaining collisions)
        for brick in bricks.copy():
            brick_rect = pygame.Rect(brick.x, brick.y, brick.width, brick.height)
            ball_rect = pygame.Rect(self.x - self.radius, self.y - self.radius, 
                                    self.width * 2, self.radius)
            
            if brick_rect.colliderect(ball_rect):
                # Check if ball was moving towards the brick (not passing through)
                prev_y = self.y - self.speed_y
                if prev_y < brick.y and self.y >= brick.y:
                    # Ball hit the top of the brick - bounce it back
                    self.speed_y *= -1
                    brick.health -= 1
                    if brick.health <= 0:
                        bricks.remove(brick)
                elif prev_y >= brick.y + brick.height and self.y < brick.y + brick.height:
                    # Ball passed through from bottom - lose life
                    return False
                else:
                    # Ball is colliding but not from top or bottom - handle as side collision
                    self.speed_x *= -1
                    if brick.health <= 0:
                        bricks.remove(brick)
        
        return True

class Brick(pygame.sprite.Sprite):
    def __init__(self, x, y, color):
        super().__init__()
        self.width = BRICK_WIDTH
        self.height = BRICK_HEIGHT
        self.x = x
        self.y = y
        self.color = color
        self.health = 1
    
    def update(self):
        pass

def create_bricks():
    bricks = []
    colors = [RED, GREEN, BLUE, YELLOW, WHITE]
    
    for row in range(BRICK_ROWS):
        for col in range(BRICK_COLS):
            x = BRICK_OFFSET_LEFT + col * (BRICK_WIDTH + 5)
            y = BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + 5)
            color = colors[row % len(colors)]
            bricks.append(Brick(x, y, color))
    
    return pygame.sprite.Group(bricks)

def draw_game(screen, paddle, ball, bricks, score, lives):
    # Clear screen
    screen.fill(BLACK)
    
    # Draw bricks
    for brick in bricks:
        pygame.draw.rect(screen, brick.color, (brick.x, brick.y, brick.width, brick.height))
    
    # Draw paddle
    pygame.draw.rect(screen, PADDLE_COLOR, 
                     (paddle.x, paddle.y, paddle.width, paddle.height))
    
    # Draw ball
    pygame.draw.circle(screen, ball.color, (int(ball.x), int(ball.y)), ball.radius)
    
    # Draw score and lives
    score_text = font.render(f"Score: {score}", True, WHITE)
    screen.blit(score_text, (10, 10))
    
    lives_text = font.render(f"Lives: {lives}", True, WHITE)
    screen.blit(lives_text, (SCREEN_WIDTH - 100, 10))
    
    pygame.display.flip()

def check_collisions(ball, paddle, bricks):
    # Ball vs Paddle collision (check after ball update)
    if ball.x >= paddle.x and ball.x <= paddle.x + paddle.width:
        if ball.y + ball.radius >= SCREEN_HEIGHT - paddle.height:
            ball.speed_y *= -1
    
    # Ball vs Brick collision - check each brick
    for brick in bricks.copy():
        brick_rect = pygame.Rect(brick.x, brick.y, brick.width, brick.height)
        ball_rect = pygame.Rect(ball.x - ball.radius, ball.y - ball.radius, 
                                ball.width * 2, ball.radius)
        
        if brick_rect.colliderect(ball_rect):
            # Check if ball was moving towards the brick (not passing through)
            prev_y = ball.y - ball.speed_y
            if prev_y < brick.y and ball.y >= brick.y:
                ball.speed_y *= -1
                brick.health -= 1
                if brick.health <= 0:
                    bricks.remove(brick)

def game_loop():
    clock = pygame.time.Clock()
    keys = pygame.key.get_pressed()
    
    paddle = Paddle()
    ball = Ball()
    bricks = create_bricks()
    
    running = True
    score = 0
    lives = 3
    game_over = False
    win_game = False
    
    while running:
        # Event handling
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE and lives > 0:
                    ball.speed_x *= -1
                    ball.speed_y = BALL_SPEED_Y
        
        # Game loop
        while not game_over and not win_game:
            clock.tick(60)
            
            # Handle events
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
            
            keys = pygame.key.get_pressed()
            
            # Update paddle
            paddle.update(keys)
            
            # Update ball
            collision_occurred = ball.update(bricks)
            
            # If ball fell below paddle - lose life
            if not collision_occurred:
                lives -= 1
            
            # Check collisions
            check_collisions(ball, paddle, bricks)
            
            # Update score
            for brick in bricks:
                if brick.health <= 0:
                    score += 10
            
            # Check win condition
            if len(bricks) == 0:
                win_game = True
            
            # Draw game
            draw_game(screen, paddle, ball, bricks, score, lives)
        
        # Game over screen
        if game_over:
            game_text = font.render("GAME OVER", True, RED)
            restart_text = font.render("Press R to Restart", True, WHITE)
            
            screen.fill(BLACK)
            screen.blit(game_text, (SCREEN_WIDTH // 2 - 100, SCREEN_HEIGHT // 2 - 50))
            screen.blit(restart_text, (SCREEN_WIDTH // 2 - 100, SCREEN_HEIGHT // 2 + 20))
            pygame.display.flip()
            
            # Wait for restart key
            while True:
                for event in pygame.event.get():
                    if event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_r:
                            game_over = False
                            win_game = False
                            score = 0
                            lives = 3
                            ball.speed_x = BALL_SPEED_X
                            ball.speed_y = BALL_SPEED_Y
                            bricks = create_bricks()
                            break
        
        pygame.quit()

if __name__ == "__main__":
    game_loop()
