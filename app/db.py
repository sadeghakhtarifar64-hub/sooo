from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Base

engine = None
Session = None


def init(url: str) -> None:
    global engine, Session
    engine = create_async_engine(url, pool_pre_ping=True)
    Session = async_sessionmaker(engine, expire_on_commit=False)


async def create_all() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
