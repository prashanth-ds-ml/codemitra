"""pytest configuration for brick-breaker tests"""
import pytest

# Set asyncio default fixture loop scope to avoid deprecation warnings
@pytest.fixture(scope="function")
def event_loop():
    """Create an instance of the default event loop for each test function."""
    import asyncio
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()
