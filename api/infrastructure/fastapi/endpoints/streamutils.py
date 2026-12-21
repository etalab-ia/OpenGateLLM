from collections.abc import AsyncGenerator
from contextlib import aclosing

from api.domain.provider.entities import ProviderChunkResponse
from api.infrastructure.fastapi._streamingresponsewithstatuscode import StreamChunk


async def _as_stream_chunks(chunks: AsyncGenerator[ProviderChunkResponse]) -> AsyncGenerator[StreamChunk]:
    first_chunk = True

    # async for does not close what it consumes: a disconnect must reach the use case's finally, which bills the delivered tokens
    async with aclosing(chunks):
        async for chunk in chunks:
            failed = chunk.status_code // 100 != 2

            # the response status comes from the first chunk, so it goes unframed: it is the body the client parses
            if failed and first_chunk:
                yield chunk.content, chunk.status_code
                return

            line = f"event: error\ndata: {chunk.content}" if failed else chunk.content
            yield f"{line}\n\n", chunk.status_code
            first_chunk = False
