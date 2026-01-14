"""
FastAPI backend for the 2D shooting game
Handles WebSocket connections, game state, and real-time updates
"""
import asyncio
import json
from typing import Dict, Set
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from game import GameState

# Global game state
game_state = GameState()
connected_clients: Dict[str, WebSocket] = {}
player_inputs: Dict[str, Dict] = {}  # player_id -> current input state
client_counter = 0
game_loop_task = None


class ConnectionManager:
    def __init__(self):
        self.active_connections: Dict[str, WebSocket] = {}

    async def connect(self, websocket: WebSocket, client_id: str):
        await websocket.accept()
        self.active_connections[client_id] = websocket

    def disconnect(self, client_id: str):
        if client_id in self.active_connections:
            del self.active_connections[client_id]

    async def send_personal_message(self, message: dict, client_id: str):
        if client_id in self.active_connections:
            try:
                await self.active_connections[client_id].send_json(message)
            except:
                pass

    async def broadcast(self, message: dict):
        for client_id in list(self.active_connections.keys()):
            await self.send_personal_message(message, client_id)


manager = ConnectionManager()


async def game_loop():
    """Main game loop running at ~60fps"""
    while True:
        # Process player inputs
        for player_id, inputs in list(player_inputs.items()):
            dx, dy = 0, 0
            if inputs.get("w"):
                dy -= 1
            if inputs.get("s"):
                dy += 1
            if inputs.get("a"):
                dx -= 1
            if inputs.get("d"):
                dx += 1

            if dx != 0 or dy != 0:
                # Normalize diagonal movement
                if dx != 0 and dy != 0:
                    dx *= 0.707
                    dy *= 0.707
                game_state.move_entity(player_id, dx, dy)

        # Update game state
        events = game_state.update()

        # Send state to all clients
        for client_id in list(manager.active_connections.keys()):
            state = game_state.get_state_for_client(client_id)
            state["events"] = events
            await manager.send_personal_message({"type": "state", "data": state}, client_id)

        await asyncio.sleep(1/60)  # ~60fps


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown events"""
    global game_loop_task
    # Startup: create game loop
    game_loop_task = asyncio.create_task(game_loop())
    print("Game server started!")
    print("Backend URL: http://localhost:8000")
    yield
    # Shutdown: cancel game loop
    if game_loop_task:
        game_loop_task.cancel()
        try:
            await game_loop_task
        except asyncio.CancelledError:
            pass


app = FastAPI(lifespan=lifespan)

# Enable CORS for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Store player names
player_names: Dict[str, str] = {}

@app.websocket("/ws/{client_id}")
async def websocket_endpoint(websocket: WebSocket, client_id: str):
    global client_counter

    await manager.connect(websocket, client_id)

    # Wait for the first message to get player name
    try:
        first_message = await websocket.receive_text()
        first_data = json.loads(first_message)

        if first_data.get("type") == "set_name":
            player_name = first_data.get("data", {}).get("name", client_id)
            player_names[client_id] = player_name
        else:
            player_names[client_id] = client_id
    except:
        player_names[client_id] = client_id

    # Spawn player for this client
    game_state.spawn_player(client_id, player_names.get(client_id, client_id))
    player_inputs[client_id] = {"w": False, "a": False, "s": False, "d": False}

    # Send initial state
    initial_state = game_state.get_state_for_client(client_id)
    await manager.send_personal_message({"type": "init", "data": initial_state}, client_id)

    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)

            if message["type"] == "input":
                # Update input state
                input_data = message["data"]
                if client_id in player_inputs:
                    player_inputs[client_id].update(input_data)

            elif message["type"] == "view_angle":
                # Update player's view angle based on mouse position
                angle = message["data"]["angle"]
                game_state.set_entity_view_angle(client_id, angle)

            elif message["type"] == "shoot":
                # Handle shooting
                target_x = message["data"]["x"]
                target_y = message["data"]["y"]
                game_state.shoot(client_id, target_x, target_y)

            elif message["type"] == "respawn":
                # Respawn player
                if client_id not in game_state.entities or game_state.entities[client_id].health <= 0:
                    game_state.spawn_player(client_id, player_names.get(client_id, client_id))

    except WebSocketDisconnect:
        manager.disconnect(client_id)
        if client_id in player_inputs:
            del player_inputs[client_id]
        if client_id in game_state.entities:
            del game_state.entities[client_id]
        if client_id in player_names:
            del player_names[client_id]


@app.get("/health")
async def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
