from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any


class FirstPacketProbe:
    """Buffers the first tokens of a stream before exposing them to the user."""

    def __init__(self, buffer_size: int = 50):
        self.buffer_size = buffer_size
        self.buffer: list[str] = []
        self.is_first_packet_received = False

    async def probe_stream(
        self,
        stream_generator: AsyncGenerator[str, None],
        on_success: Callable[[], Awaitable[None]],
        on_failure: Callable[[Exception], Awaitable[Any]],
    ) -> AsyncGenerator[str, None]:
        fallback_stream: AsyncGenerator[str, None] | None = None
        try:
            async for token in stream_generator:
                self.buffer.append(token)
                if len(self.buffer) >= self.buffer_size:
                    self.is_first_packet_received = True
                    await on_success()
                    for buffered_token in self.buffer:
                        yield buffered_token
                    async for remaining_token in stream_generator:
                        yield remaining_token
                    return

            if not self.is_first_packet_received:
                self.is_first_packet_received = True
                await on_success()
            for buffered_token in self.buffer:
                yield buffered_token
        except Exception as exc:
            if self.is_first_packet_received:
                raise
            fallback_stream = await on_failure(exc)
            if fallback_stream:
                async for token in fallback_stream:
                    yield token
        finally:
            await stream_generator.aclose()
            if fallback_stream is not None:
                await fallback_stream.aclose()
