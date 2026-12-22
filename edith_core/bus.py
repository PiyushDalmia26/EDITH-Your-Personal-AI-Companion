"""Live events (for the interface) and background tasks (for the Chrome agent)."""

import queue
import threading
import time
import uuid


class EventBus:
    """Fan-out of small JSON events to every open EDITH window."""

    def __init__(self):
        self._subs = set()
        self._lock = threading.Lock()
        self.ui_visible_at = 0.0

    def subscribe(self):
        q = queue.Queue(maxsize=1000)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._subs.discard(q)

    def publish(self, type_, **data):
        event = {"type": type_, "ts": int(time.time() * 1000), **data}
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                pass

    def ui_active(self):
        """True when an EDITH window is open and was visible in the last 40 seconds."""
        with self._lock:
            has_subs = bool(self._subs)
        return has_subs and time.time() - self.ui_visible_at < 40


bus = EventBus()


class TaskManager:
    """Keeps track of background tasks so the interface can show and steer them."""

    def __init__(self):
        self._tasks = {}
        self._lock = threading.Lock()

    def create(self, title, kind="browser"):
        task = {"id": uuid.uuid4().hex[:10], "title": title, "kind": kind, "status": "running",
                "steps": [], "result": "", "question": "", "created": int(time.time() * 1000)}
        task["_event"] = threading.Event()
        task["_answer"] = None
        task["_cancel"] = threading.Event()
        with self._lock:
            self._tasks[task["id"]] = task
            if len(self._tasks) > 40:  # forget the oldest finished tasks
                for old in sorted(self._tasks.values(), key=lambda t: t["created"])[:-40]:
                    if old["status"] not in ("running", "waiting"):
                        self._tasks.pop(old["id"], None)
        self.publish(task)
        return task

    @staticmethod
    def public(task):
        return {k: v for k, v in task.items() if not k.startswith("_")}  # internal fields stay private

    def publish(self, task):
        bus.publish("task_update", task=self.public(task))

    def get(self, task_id):
        return self._tasks.get(task_id)

    def list(self):
        with self._lock:
            tasks = sorted(self._tasks.values(), key=lambda t: t["created"], reverse=True)
        return [self.public(t) for t in tasks]

    def step(self, task, text):
        task["steps"].append({"ts": int(time.time() * 1000), "text": text})
        task["steps"] = task["steps"][-30:]
        self.publish(task)

    def finish(self, task, status, result):
        task["status"], task["result"], task["question"] = status, result, ""
        self.publish(task)

    def wait_for_user(self, task, kind, question, timeout=600):
        """Pause the task until the user answers in the interface. Returns 'yes', 'no', or 'cancel'."""
        task["status"], task["waiting_for"], task["question"] = "waiting", kind, question
        task["_answer"] = None
        task["_event"].clear()
        self.publish(task)
        bus.publish("attention", text=question, task_id=task["id"])
        answered = task["_event"].wait(timeout)
        task["status"], task["question"], task["waiting_for"] = "running", "", ""
        self.publish(task)
        if task["_cancel"].is_set():
            return "cancel"
        return task["_answer"] if answered else "no"

    def answer(self, task_id, answer):
        task = self._tasks.get(task_id)
        if not task:
            return False
        if answer == "cancel":
            task["_cancel"].set()
        task["_answer"] = answer
        task["_event"].set()
        return True


tasks = TaskManager()
