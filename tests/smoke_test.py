"""Quick API smoke test.

This is a standalone script (not a pytest test module).
Run with: `.venv/bin/python tests/smoke_test.py`
"""
import sys
import requests

BASE = "http://localhost:8000"
PASS = True

def check(label, r, expected=200):
    global PASS
    ok = r.status_code == expected
    status = "OK" if ok else "FAIL"
    print(f"  [{status}] {label}: {r.status_code}", end="")
    if ok:
        try:
            print(f" => {r.json()}")
        except Exception:
            print()
    else:
        print(f" => {r.text[:200]}")
        PASS = False

def main() -> int:
    print("=== TG Copier Pro — Smoke Test ===\n")

    # 1
    r = requests.get(f"{BASE}/health")
    check("Health", r)

    # 2
    r = requests.post(f"{BASE}/auth/login", json={"username": "admin", "password": "changeme"})
    check("Login", r)
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3
    r = requests.post(f"{BASE}/channels", json={"tg_channel_id": "12345", "name": "Test Channel"}, headers=headers)
    check("Create channel", r, expected=201)

    # 4
    r = requests.post(
        f"{BASE}/accounts",
        json={
            "type": "ctrader",
            "label": "Demo cTrader",
            "credentials": {"client_id": "x", "client_secret": "x", "access_token": "x", "account_id": "999"},
        },
        headers=headers,
    )
    check("Create account", r, expected=201)

    # 5
    r = requests.post(f"{BASE}/routing", json={"channel_id": 1, "account_id": 1}, headers=headers)
    check("Create route", r, expected=201)

    # 6
    r = requests.get(f"{BASE}/signals", headers=headers)
    check("List signals", r)

    # 7
    r = requests.get(f"{BASE}/trades", headers=headers)
    check("List trades", r)

    # 8
    r = requests.get(f"{BASE}/dashboard/stats", headers=headers)
    check("Dashboard", r)

    # 9
    r = requests.get(f"{BASE}/telegram/status", headers=headers)
    check("TG status", r)

    # 10 - List channels
    r = requests.get(f"{BASE}/channels", headers=headers)
    check("List channels", r)

    # 11 - List accounts
    r = requests.get(f"{BASE}/accounts", headers=headers)
    check("List accounts", r)

    # 12 - List routing
    r = requests.get(f"{BASE}/routing", headers=headers)
    check("List routing", r)

    print(f"\n{'ALL TESTS PASSED' if PASS else 'SOME TESTS FAILED'}")
    return 0 if PASS else 1


if __name__ == "__main__":
    raise SystemExit(main())
