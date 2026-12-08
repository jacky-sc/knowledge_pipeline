import json
import os
from typing import List, Any
from .models import VerifiedFact

def json_serial(obj):
    """JSON serializer for objects not serializable by default json code"""
    import datetime
    if isinstance(obj, (datetime.datetime, datetime.date)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")

class EventStore:
    def __init__(self, log_path: str = "brain_events.jsonl"):
        self.log_path = log_path

    def emit(self, event_type: str, data: Any):
        with open(self.log_path, "a", encoding="utf-8") as f:
            line = json.dumps({"event": event_type, "data": data}, default=json_serial)
            f.write(line + "\n")

    def read_all(self) -> List[dict]:
        if not os.path.exists(self.log_path):
            return []
        results = []
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    results.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return results

    def get_done_conversation_ids(self) -> List[str]:
        # Check the log for completed extraction runs
        done = set()
        for event in self.read_all():
            if event.get("event") == "extraction_complete":
                done.add(event["data"]["conversation_id"])
        return list(done)
