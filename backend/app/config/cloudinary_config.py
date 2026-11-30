import asyncio
import time

from app.config.env_config import GetEnv
from app.utils.logger import logger


class CloudinaryConfig:
    _initialized: bool = False
    _health_status: bool = False
    _last_health_check_at: float = 0.0
    _health_check_ttl_seconds: float = 60.0

    @classmethod
    def initialize(cls):
        if cls._initialized:
            return

        import cloudinary

        cloudinary.config(
            cloud_name=GetEnv.cloudinary.cloud_name(),
            api_key=GetEnv.cloudinary.api_key(),
            api_secret=GetEnv.cloudinary.api_secret(),
            secure=True,
        )

        cls._initialized = True
        logger.info("Cloudinary initialized")

    @classmethod
    async def health_check(cls) -> bool:
        now = time.monotonic()
        if now - cls._last_health_check_at < cls._health_check_ttl_seconds:
            return cls._health_status
        try:
            import cloudinary.api

            # Ensure configuration is initialized
            if not cls._initialized:
                cls.initialize()

            # Bound the SDK request and keep blocking I/O off the event loop.
            await asyncio.wait_for(
                asyncio.to_thread(cloudinary.api.ping, timeout=5), timeout=6
            )
            cls._health_status = True
            cls._last_health_check_at = now
            return True
        except Exception as e:
            logger.error(f"Cloudinary health check failed: {e}")
            cls._health_status = False
            cls._last_health_check_at = now
            return False

    @classmethod
    def is_healthy(cls) -> bool:
        """Sync method to check cached health status without awaiting."""
        return cls._health_status

    @classmethod
    async def shutdown(cls):
        # No real connection to close (same as TS)
        logger.info("Cloudinary shutdown (no-op)")


# Export-style usage
cloudinary_instance = None
