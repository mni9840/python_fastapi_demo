from datetime import datetime, timedelta, timezone
from typing import Optional

import logging
import time

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Security configuration
# ---------------------------------------------------------------------------
# In production: load SECRET_KEY from an environment variable, never hard-code it
SECRET_KEY = "change-me-in-production-use-a-long-random-string"
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [EMAIL] %(message)s",
    datefmt="%H:%M:%S",
)


# ---------------------------------------------------------------------------
# In-memory user store  (password = bcrypt hash of "secret")
# ---------------------------------------------------------------------------
fake_users: dict[str, dict] = {
    "alice": {
        "username": "alice",
        "hashed_password": pwd_context.hash("secret"),
    },
    "bob": {
        "username": "bob",
        "hashed_password": pwd_context.hash("password123"),
    },
}


# ---------------------------------------------------------------------------
# WebSocket — connection manager
# ---------------------------------------------------------------------------
class ConnectionManager:
    """Tracks all active WebSocket connections and broadcasts messages."""

    def __init__(self):
        self.active: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.append(ws)

    def disconnect(self, ws: WebSocket):
        self.active.remove(ws)

    async def broadcast(self, message: str):
        for ws in list(self.active):
            await ws.send_text(message)


manager = ConnectionManager()


# ---------------------------------------------------------------------------
# Background task — email notification
# ---------------------------------------------------------------------------
def send_task_created_email(username: str, task_id: int, task_title: str) -> None:
    """Simulates sending an email notification after a task is created.
    Replace the body of this function with real SMTP / SendGrid / SES logic.
    """
    time.sleep(0.5)           # simulate network latency of real email sending
    logging.info(
        "To: %s | Subject: Task #%d created | Body: Your task '%s' was created successfully.",
        username,
        task_id,
        task_title,
    )


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def authenticate_user(username: str, password: str) -> dict | None:
    user = fake_users.get(username)
    if not user or not verify_password(password, user["hashed_password"]):
        return None
    return user


def create_access_token(data: dict, expires_delta: timedelta) -> str:
    payload = data.copy()
    payload["exp"] = datetime.now(timezone.utc) + expires_delta
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    """Dependency — validates the JWT and returns the user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str | None = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = fake_users.get(username)
    if user is None:
        raise credentials_exception
    return user


# ---------------------------------------------------------------------------
# Pydantic model for the token response
# ---------------------------------------------------------------------------
class Token(BaseModel):
    access_token: str
    token_type: str


# ---------------------------------------------------------------------------
# App instance
# ---------------------------------------------------------------------------
app = FastAPI(title="Task Manager API", version="1.0.0")


# ---------------------------------------------------------------------------
# Auth route
# ---------------------------------------------------------------------------
@app.post("/auth/token", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends()):
    """Exchange username + password for a JWT access token."""
    user = authenticate_user(form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token(
        data={"sub": user["username"]},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )
    return Token(access_token=token, token_type="bearer")


# ---------------------------------------------------------------------------
# Domain model
# ---------------------------------------------------------------------------
class Task(BaseModel):
    """Represents a task returned from the API (includes the id)."""
    id: int
    title: str
    description: Optional[str] = None
    completed: bool = False


class TaskCreate(BaseModel):
    """Payload for creating a new task (no id — server assigns it)."""
    title: str
    description: Optional[str] = None
    completed: bool = False


class TaskUpdate(BaseModel):
    """Payload for updating a task (all fields are optional)."""
    title: Optional[str] = None
    description: Optional[str] = None
    completed: Optional[bool] = None


# ---------------------------------------------------------------------------
# In-memory "database"
# ---------------------------------------------------------------------------
db: dict[int, Task] = {}   # { task_id: Task }
_next_id: int = 1          # simple auto-increment counter


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
def _get_task_or_404(task_id: int) -> Task:
    task = db.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail=f"Task {task_id} not found")
    return task


# ---------------------------------------------------------------------------
# Routes — CRUD
# ---------------------------------------------------------------------------

# CREATE  — protected: requires a valid JWT
@app.post("/tasks", response_model=Task, status_code=201)
def create_task(
    payload: TaskCreate,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user),
):
    """Create a new task and queue an email notification in the background."""
    global _next_id
    task = Task(id=_next_id, **payload.model_dump())
    db[_next_id] = task
    _next_id += 1

    # Queued here — runs after the 201 response is already sent to the client
    background_tasks.add_task(
        send_task_created_email,
        username=current_user["username"],
        task_id=task.id,
        task_title=task.title,
    )
    background_tasks.add_task(
        manager.broadcast,
        f'{{"event":"task_created","task_id":{task.id},"title":"{task.title}","by":"{current_user["username"]}"}}',
    )

    return task


# READ ALL
@app.get("/tasks", response_model=list[Task])
def list_tasks():
    """Return all tasks."""
    return list(db.values())


# READ ONE
@app.get("/tasks/{task_id}", response_model=Task)
def get_task(task_id: int):
    """Return a single task by ID."""
    return _get_task_or_404(task_id)


# UPDATE
@app.put("/tasks/{task_id}", response_model=Task)
def update_task(task_id: int, payload: TaskUpdate):
    """Partially update a task (only supplied fields are changed)."""
    task = _get_task_or_404(task_id)
    updated_data = task.model_dump()
    for field, value in payload.model_dump(exclude_unset=True).items():
        updated_data[field] = value
    db[task_id] = Task(**updated_data)
    return db[task_id]


# DELETE
@app.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int):
    """Delete a task by ID."""
    _get_task_or_404(task_id)
    del db[task_id]


# ---------------------------------------------------------------------------
# WebSocket endpoint — real-time task notifications
# ---------------------------------------------------------------------------
@app.websocket("/ws/tasks")
async def websocket_tasks(ws: WebSocket):
    """Connect to receive a live JSON event whenever any task is created."""
    await manager.connect(ws)
    try:
        while True:
            # Keep the connection alive; also lets the client send messages
            data = await ws.receive_text()
            await ws.send_text(f'{{"echo":"{data}"}}')
    except WebSocketDisconnect:
        manager.disconnect(ws)


# ---------------------------------------------------------------------------
# Root — health check
# ---------------------------------------------------------------------------
@app.get("/")
def root():
    return {"message": "Task Manager API is running"}
