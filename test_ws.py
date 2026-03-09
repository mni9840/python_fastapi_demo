"""
Quick end-to-end test for the WebSocket broadcast.
Run with:  ./venv/bin/python test_ws.py
"""
import asyncio
import json
import urllib.request

import websockets


async def test():
    # 1. Connect WebSocket listener FIRST
    async with websockets.connect("ws://localhost:8000/ws/tasks") as ws:
        print("[WS]   Connected to ws://localhost:8000/ws/tasks")

        # 2. Get JWT via HTTP
        req = urllib.request.Request(
            "http://localhost:8000/auth/token",
            data=b"username=alice&password=secret",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        token = json.loads(urllib.request.urlopen(req).read())["access_token"]
        print("[HTTP] Token obtained")

        # 3. Create a task via HTTP — this triggers the broadcast
        task_req = urllib.request.Request(
            "http://localhost:8000/tasks",
            data=json.dumps({"title": "WebSocket test task"}).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        task = json.loads(urllib.request.urlopen(task_req).read())
        print(f"[HTTP] Task created → {task}")

        # 4. Wait for the broadcast
        msg = await asyncio.wait_for(ws.recv(), timeout=5)
        print(f"[WS]   Broadcast received → {msg}")

        # 5. Test echo (client sends → server echoes back)
        await ws.send("hello")
        echo = await asyncio.wait_for(ws.recv(), timeout=5)
        print(f"[WS]   Echo received → {echo}")

        print("\n✓ All WebSocket tests passed!")


asyncio.run(test())
