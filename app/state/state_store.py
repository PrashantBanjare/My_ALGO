"""Hot state store -- the 'survive a restart' layer.

If the process dies mid-session (crash, deploy, power cut), on restart we must
recover: are we RUNNING or STOPPED, is there an open position with its trailing
SL, and where do the day's risk counters stand. That live state is kept here.

Two implementations behind one interface:
  * RedisStateStore   -- production (fast, shared, survives a process restart)
  * InMemoryStateStore -- tests and single-process paper runs

Durable *history* (every trade/signal for the dashboard & backtest) lives in
Postgres via repositories.py -- this store is only the small, frequently-updated
'where are we right now' snapshot.
"""
import json
from abc import ABC, abstractmethod
from typing import Optional

from app.core.enums import BotState
from app.core.models import Position


class StateStore(ABC):
    @abstractmethod
    async def set_bot_state(self, state: BotState) -> None: ...
    @abstractmethod
    async def get_bot_state(self) -> Optional[BotState]: ...
    @abstractmethod
    async def save_position(self, position: Position) -> None: ...
    @abstractmethod
    async def load_position(self) -> Optional[Position]: ...
    @abstractmethod
    async def clear_position(self) -> None: ...
    @abstractmethod
    async def save_risk(self, snapshot: dict) -> None: ...
    @abstractmethod
    async def load_risk(self) -> Optional[dict]: ...


class InMemoryStateStore(StateStore):
    def __init__(self) -> None:
        self._bot_state: Optional[BotState] = None
        self._position: Optional[str] = None     # serialized Position JSON
        self._risk: Optional[dict] = None

    async def set_bot_state(self, state: BotState) -> None:
        self._bot_state = state

    async def get_bot_state(self) -> Optional[BotState]:
        return self._bot_state

    async def save_position(self, position: Position) -> None:
        self._position = position.model_dump_json()

    async def load_position(self) -> Optional[Position]:
        return Position.model_validate_json(self._position) if self._position else None

    async def clear_position(self) -> None:
        self._position = None

    async def save_risk(self, snapshot: dict) -> None:
        self._risk = snapshot

    async def load_risk(self) -> Optional[dict]:
        return self._risk


class RedisStateStore(StateStore):
    """Production store. Keys are namespaced so one Redis can hold many things."""

    def __init__(self, redis_client, prefix: str = "algo:state") -> None:
        self.r = redis_client                    # redis.asyncio client
        self.p = prefix

    async def set_bot_state(self, state: BotState) -> None:
        await self.r.set(f"{self.p}:bot", state.value)

    async def get_bot_state(self) -> Optional[BotState]:
        v = await self.r.get(f"{self.p}:bot")
        return BotState(v.decode() if isinstance(v, bytes) else v) if v else None

    async def save_position(self, position: Position) -> None:
        await self.r.set(f"{self.p}:position", position.model_dump_json())

    async def load_position(self) -> Optional[Position]:
        v = await self.r.get(f"{self.p}:position")
        if not v:
            return None
        return Position.model_validate_json(v)

    async def clear_position(self) -> None:
        await self.r.delete(f"{self.p}:position")

    async def save_risk(self, snapshot: dict) -> None:
        await self.r.set(f"{self.p}:risk", json.dumps(snapshot))

    async def load_risk(self) -> Optional[dict]:
        v = await self.r.get(f"{self.p}:risk")
        return json.loads(v) if v else None