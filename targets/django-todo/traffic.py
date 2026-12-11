import random

import httpx

TITLES = ["Buy milk", "Call mom", "Fix bike", "Read book", "  ", "Water plants", "Book flight"]


def session(rng):
    steps = [("GET", "/api/todos/", None)]
    for _ in range(rng.randint(1, 3)):
        body = {"title": rng.choice(TITLES)}
        if rng.random() < 0.3:
            body["done"] = True
        steps.append(("POST", "/api/todos/", body))
    steps += [
        ("POST", "/api/todos/", rng.choice([{}, {"done": True}])),
        ("GET", f"/api/todos/{rng.randint(1, 4)}/", None),
        ("PATCH", f"/api/todos/{rng.randint(1, 4)}/", {"done": rng.random() < 0.5}),
        ("GET", "/api/todos/?done=" + rng.choice(["true", "false"]), None),
        ("DELETE", f"/api/todos/{rng.randint(1, 6)}/", None),
        ("GET", "/api/todos/99/", None),
        ("DELETE", "/api/todos/99/", None),
    ]
    return steps


def run(base_url, reset, seed=7, sessions=20, on_session=None):
    rng = random.Random(seed)
    sent = 0
    with httpx.Client(base_url=base_url) as http:
        for i in range(sessions):
            reset()
            steps = session(rng)
            for method, path, body in steps:
                http.request(method, path, json=body, headers={"X-Parity-Session": f"s{i}"})
            sent += len(steps)
            if on_session:
                on_session(f"s{i}", len(steps))
    return sent
