import asyncio
from typing import Any

TERMINAL_RUN_STATUSES = frozenset({"completed", "failed"})

# Canal global: recibe una copia de todos los eventos de todas las ejecuciones (sin historial).
GLOBAL_CHANNEL = "__global__"


class FlowEventBus:
    """Bus en memoria por ejecución: guarda el historial y reenvía eventos a los suscriptores SSE."""

    def __init__(self) -> None:
        self._history: dict[str, list[dict[str, Any]]] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        self._seq: dict[str, int] = {}

    def publish(self, run_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        seq = self._seq.get(run_id, 0) + 1
        self._seq[run_id] = seq
        event = {"seq": seq, "run_id": run_id, **payload}
        self._history.setdefault(run_id, []).append(event)
        for queue in self._subscribers.get(run_id, set()):
            queue.put_nowait(event)
        for queue in self._subscribers.get(GLOBAL_CHANNEL, set()):
            queue.put_nowait(event)
        return event

    def history(self, run_id: str) -> list[dict[str, Any]]:
        return list(self._history.get(run_id, []))

    def subscribe(self, run_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._subscribers.setdefault(run_id, set()).add(queue)
        return queue

    def unsubscribe(self, run_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.get(run_id, set()).discard(queue)

    @staticmethod
    def is_terminal(event: dict[str, Any]) -> bool:
        return event.get("type") == "run" and event.get("status") in TERMINAL_RUN_STATUSES
