import random

import httpx


def run(base_url, reset, seed=7, sessions=6, on_session=None):
    rng = random.Random(seed)
    sent = 0
    with httpx.Client(base_url=base_url) as http:
        for i in range(sessions):
            reset()
            headers = {"X-Parity-Session": f"shopper-{i}"}
            items = [{"id": rng.choice([1, 3, 4]), "qty": rng.randint(1, 3)} for _ in range(2)]
            steps = [("GET", "/products", None), ("GET", f"/products/{rng.randint(1, 4)}", None),
                     ("GET", "/products/99", None), ("POST", "/carts", {"items": items})]
            for method, path, body in steps:
                http.request(method, path, json=body, headers=headers)
            cart_id = http.post("/carts", json={"items": items[:1]}, headers=headers).json()["id"]
            http.get(f"/carts/{cart_id}", headers=headers)
            n = len(steps) + 2
            sent += n
            if on_session:
                on_session(f"shopper-{i}", n)
    return sent
