import threading
import time


class Snowflake:
    def __init__(self, worker_id: int = 1):
        self.worker_id = worker_id & 0x3FF
        self.sequence = 0
        self.last_ms = -1
        self.lock = threading.Lock()

    def next_id(self) -> str:
        with self.lock:
            now = int(time.time() * 1000)
            if now == self.last_ms:
                self.sequence = (self.sequence + 1) & 0xFFF
                if self.sequence == 0:
                    while now <= self.last_ms:
                        now = int(time.time() * 1000)
            else:
                self.sequence = 0
            self.last_ms = now
            value = ((now - 1700000000000) << 22) | (self.worker_id << 12) | self.sequence
            return str(value)


snowflake = Snowflake()
