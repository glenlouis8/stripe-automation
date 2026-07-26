import asyncio
import json
from pathlib import Path

from app.agent import classify_node

DATASET_PATH = Path(__file__).parent.parent / "eval" / "labeled_events.json"


async def run_eval():
    dataset = json.loads(DATASET_PATH.read_text())

    correct = 0
    mismatches = []

    for case in dataset:
        result = await classify_node({"event": case["event"]})
        predicted = result["classification"]
        expected = case["label"]

        if predicted == expected:
            correct += 1
        else:
            mismatches.append((case["event"]["id"], expected, predicted))

    total = len(dataset)
    print(f"Accuracy: {correct}/{total} ({correct / total:.0%})")

    if mismatches:
        print("\nMismatches:")
        for event_id, expected, predicted in mismatches:
            print(f"  {event_id}: expected={expected!r} got={predicted!r}")


if __name__ == "__main__":
    asyncio.run(run_eval())
