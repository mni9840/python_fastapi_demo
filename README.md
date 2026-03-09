# Task Manager API

A RESTful API built with **FastAPI** demonstrating authentication, CRUD operations, background tasks, real-time WebSocket notifications, and a full unit test suite.

---

## Table of Contents

- [Features](#features)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Local Setup](#local-setup)
- [Running the App](#running-the-app)
- [API Reference](#api-reference)
- [Running Tests](#running-tests)
- [Production Deployment](#production-deployment)
  - [Gunicorn + Uvicorn](#3-run-with-gunicorn--uvicorn-workers)
  - [Docker](#4-docker)
  - [Nginx](#5-reverse-proxy-with-nginx)
  - [AWS ECS Fargate](#6-aws-ecs-fargate)
  - [AWS App Runner](#7-aws-app-runner)
  - [Production Checklist](#8-production-checklist)

---

## Features

- Full **CRUD** for `Task` resources
- **JWT authentication** (OAuth2 password flow) on the `POST /tasks` endpoint
- **Background task** — simulated email notification on task creation
- **WebSocket** endpoint broadcasting live events to all connected clients
- **Interactive docs** auto-generated at `/docs` (Swagger UI) and `/redoc`
- **31 unit tests** covering every endpoint, auth flow, and WebSocket behaviour

---

## Project Structure

```
python_fastapi_workspace/
├── main.py            # Application — routes, models, auth, WebSocket
├── test_main.py       # Pytest unit tests (31 tests)
├── test_ws.py         # Standalone WebSocket integration test
├── requirements.txt   # Python dependencies
└── README.md
```

---

## Prerequisites

| Requirement | Version |
|-------------|---------|
| Python      | 3.11+   |
| pip         | latest  |

---

## Local Setup

### 1. Clone / open the project

```bash
cd python_fastapi_workspace
```

### 2. Create and activate a virtual environment

```bash
python3 -m venv venv
source venv/bin/activate        # macOS / Linux
# venv\Scripts\activate         # Windows
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

---

## Running the App

### Development (with auto-reload)

```bash
uvicorn main:app --reload
```

The server starts at **http://localhost:8000**.

> **Note:** `--reload` watches for file changes and restarts automatically. Never use it in production.

### Explore the interactive API docs

| URL | Description |
|-----|-------------|
| http://localhost:8000/docs | Swagger UI — try every endpoint in the browser |
| http://localhost:8000/redoc | ReDoc — clean reference documentation |

---

## API Reference

### Authentication

All auth uses the **OAuth2 password flow**. Obtain a JWT then pass it as a `Bearer` token.

#### `POST /auth/token`

Exchange credentials for a JWT access token (expires in 30 minutes).

```bash
curl -X POST http://localhost:8000/auth/token \
  -d "username=alice&password=secret" \
  -H "Content-Type: application/x-www-form-urlencoded"
```

**Response**
```json
{
  "access_token": "<jwt>",
  "token_type": "bearer"
}
```

**Built-in users**

| Username | Password     |
|----------|--------------|
| alice    | secret       |
| bob      | password123  |

---

### Tasks

| Method   | Path               | Auth required | Description          |
|----------|--------------------|:-------------:|----------------------|
| `POST`   | `/tasks`           | ✅            | Create a task        |
| `GET`    | `/tasks`           | ❌            | List all tasks       |
| `GET`    | `/tasks/{id}`      | ❌            | Get a single task    |
| `PUT`    | `/tasks/{id}`      | ❌            | Partially update     |
| `DELETE` | `/tasks/{id}`      | ❌            | Delete a task        |

#### Task schema

```json
{
  "id": 1,
  "title": "Buy groceries",
  "description": "Milk, eggs, bread",
  "completed": false
}
```

#### Quick curl examples

```bash
# Set your token once
TOKEN=$(curl -s -X POST http://localhost:8000/auth/token \
  -d "username=alice&password=secret" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# Create (requires token)
curl -X POST http://localhost:8000/tasks \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"title":"Buy groceries","description":"Milk, eggs"}'

# List all
curl http://localhost:8000/tasks

# Get one
curl http://localhost:8000/tasks/1

# Update (partial — only supplied fields change)
curl -X PUT http://localhost:8000/tasks/1 \
  -H "Content-Type: application/json" \
  -d '{"completed": true}'

# Delete
curl -X DELETE http://localhost:8000/tasks/1
```

---

### WebSocket — Live Notifications

Connect to receive a JSON event every time any task is created.

```
ws://localhost:8000/ws/tasks
```

**Broadcast payload** (pushed to all connected clients on `POST /tasks`):
```json
{
  "event": "task_created",
  "task_id": 1,
  "title": "Buy groceries",
  "by": "alice"
}
```

**Quick test using the Python client:**

```bash
./venv/bin/python test_ws.py
```

---

## Running Tests

Tests use **pytest** and FastAPI's built-in `TestClient` — no running server is required.

### Run all tests

```bash
./venv/bin/pytest test_main.py -v
```

### Run a specific test class

```bash
./venv/bin/pytest test_main.py::TestAuth -v
./venv/bin/pytest test_main.py::TestCreateTask -v
./venv/bin/pytest test_main.py::TestWebSocket -v
```

### Run a single test

```bash
./venv/bin/pytest test_main.py::TestCreateTask::test_create_task_returns_201_with_correct_fields -v
```

### Expected output

```
collected 31 items

test_main.py::TestRoot::test_root_returns_200                           PASSED
test_main.py::TestAuth::test_login_valid_credentials_returns_token      PASSED
...
test_main.py::TestWebSocket::test_websocket_receives_broadcast_on_task_create PASSED

============================== 31 passed in 13.53s ==============================
```

### Test coverage by class

| Class              | Tests | Covers |
|--------------------|------:|--------|
| `TestRoot`         | 1     | Health check |
| `TestAuth`         | 5     | Login, wrong password, unknown user, JWT payload, multi-user |
| `TestCreateTask`   | 7     | 401 (no token), 401 (bad token), 201, defaults, auto-increment, 422 (missing field) |
| `TestListTasks`    | 3     | Empty list, multiple items, no auth required |
| `TestGetTask`      | 3     | Found, 404, no auth required |
| `TestUpdateTask`   | 5     | Update title, flag, partial update, 404, empty body |
| `TestDeleteTask`   | 4     | 204, gone after delete, 404, only target deleted |
| `TestWebSocket`    | 3     | Connection, echo, broadcast on task create |

---

## Production Deployment

### 1. Harden the configuration

Before deploying, update these values — **never use the defaults in production**:

```python
# main.py
SECRET_KEY = os.environ["SECRET_KEY"]   # load from environment, not hard-coded
ACCESS_TOKEN_EXPIRE_MINUTES = 30        # adjust to your security policy
```

Generate a strong secret key:
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

Replace the in-memory `fake_users` and `db` dictionaries with a real database (e.g. PostgreSQL via SQLAlchemy).

---

### 2. Install production dependencies

```bash
pip install gunicorn
```

---

### 3. Run with Gunicorn + Uvicorn workers

Gunicorn manages multiple worker processes; each worker runs a Uvicorn ASGI event loop.

```bash
gunicorn main:app \
  -w 4 \
  -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8000 \
  --timeout 120 \
  --access-logfile - \
  --error-logfile -
```

**Worker count rule of thumb:** `2 × CPU cores + 1`

```bash
# Automatically set workers based on CPU count
WORKERS=$(( 2 * $(nproc) + 1 ))
gunicorn main:app -w $WORKERS -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

---

### 4. Docker

**`Dockerfile`**
```dockerfile
FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt gunicorn

COPY . .

EXPOSE 8000
CMD ["gunicorn", "main:app", \
     "-w", "4", \
     "-k", "uvicorn.workers.UvicornWorker", \
     "--bind", "0.0.0.0:8000"]
```

```bash
docker build -t task-manager-api .
docker run -p 8000:8000 -e SECRET_KEY=<your-secret> task-manager-api
```

---

### 5. Reverse proxy with Nginx

Place Nginx in front of Gunicorn for TLS termination, static files, and rate limiting.

```nginx
server {
    listen 443 ssl;
    server_name api.yourdomain.com;

    ssl_certificate     /etc/ssl/certs/cert.pem;
    ssl_certificate_key /etc/ssl/private/key.pem;

    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
    }

    # WebSocket support
    location /ws/ {
        proxy_pass         http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header   Upgrade $http_upgrade;
        proxy_set_header   Connection "upgrade";
    }
}
```

---

### 6. AWS ECS Fargate

ECS Fargate is the most common AWS production target for FastAPI. AWS manages the underlying servers — you only define CPU, memory, and the Docker image to run.

#### Architecture

```
Internet
    │
    ▼
Application Load Balancer (ALB)   ← HTTPS termination, health checks
    │
    ▼
ECS Service (Fargate)
    ├── Task: uvicorn main:app
    ├── Task: uvicorn main:app
    └── Task: uvicorn main:app    ← auto-scales based on CPU / request count
    │
    ▼
RDS (PostgreSQL) / ElastiCache
```

#### Step 1 — Create an ECR repository and push your image

```bash
# Authenticate Docker with ECR
aws ecr get-login-password --region <region> \
  | docker login --username AWS --password-stdin <account-id>.dkr.ecr.<region>.amazonaws.com

# Create the repository (one-time)
aws ecr create-repository --repository-name task-manager-api --region <region>

# Build, tag, and push
docker build -t task-manager-api .
docker tag task-manager-api:latest <account-id>.dkr.ecr.<region>.amazonaws.com/task-manager-api:latest
docker push <account-id>.dkr.ecr.<region>.amazonaws.com/task-manager-api:latest
```

#### Step 2 — Store your secret key in AWS Secrets Manager

```bash
aws secretsmanager create-secret \
  --name prod/task-manager/SECRET_KEY \
  --secret-string "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
```

#### Step 3 — ECS Task Definition (`task-definition.json`)

```json
{
  "family": "task-manager-api",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "arn:aws:iam::<account-id>:role/ecsTaskExecutionRole",
  "containerDefinitions": [
    {
      "name": "task-manager-api",
      "image": "<account-id>.dkr.ecr.<region>.amazonaws.com/task-manager-api:latest",
      "portMappings": [
        { "containerPort": 8000, "protocol": "tcp" }
      ],
      "secrets": [
        {
          "name": "SECRET_KEY",
          "valueFrom": "arn:aws:secretsmanager:<region>:<account-id>:secret:prod/task-manager/SECRET_KEY"
        }
      ],
      "command": [
        "gunicorn", "main:app",
        "-w", "4",
        "-k", "uvicorn.workers.UvicornWorker",
        "--bind", "0.0.0.0:8000"
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/task-manager-api",
          "awslogs-region": "<region>",
          "awslogs-stream-prefix": "ecs"
        }
      },
      "healthCheck": {
        "command": ["CMD-SHELL", "curl -f http://localhost:8000/ || exit 1"],
        "interval": 30,
        "timeout": 5,
        "retries": 3
      }
    }
  ]
}
```

#### Step 4 — Register the task definition and create the service

```bash
# Register task definition
aws ecs register-task-definition --cli-input-json file://task-definition.json

# Create ECS cluster (one-time)
aws ecs create-cluster --cluster-name task-manager-cluster

# Create the Fargate service
aws ecs create-service \
  --cluster task-manager-cluster \
  --service-name task-manager-api \
  --task-definition task-manager-api \
  --desired-count 2 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[<subnet-id>],securityGroups=[<sg-id>],assignPublicIp=ENABLED}" \
  --load-balancers "targetGroupArn=<target-group-arn>,containerName=task-manager-api,containerPort=8000"
```

#### Step 5 — Deploy a new image version

```bash
# Push a new image (same tag: latest)
docker build -t task-manager-api .
docker push <account-id>.dkr.ecr.<region>.amazonaws.com/task-manager-api:latest

# Force ECS to pull the new image with a rolling update
aws ecs update-service \
  --cluster task-manager-cluster \
  --service task-manager-api \
  --force-new-deployment
```

ECS performs a **rolling deployment** by default — new tasks start before old ones are stopped, keeping the service available throughout.

---

### 7. AWS App Runner

App Runner is the simplest AWS deployment option. It sits on top of ECS Fargate but requires zero cluster, load balancer, or networking configuration — ideal for getting to production quickly.

#### What you get automatically

- HTTPS endpoint (e.g. `https://abc123.us-east-1.awsapprunner.com`)
- Auto-scaling (scale to zero supported)
- Rolling deployments on new image push
- Built-in health checks
- No VPC, ALB, or task definition management needed

#### Step 1 — Push your image to ECR

Follow **ECS Fargate Step 1** above — App Runner pulls from ECR.

#### Step 2 — Store your secret

```bash
aws secretsmanager create-secret \
  --name prod/task-manager/SECRET_KEY \
  --secret-string "$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
```

#### Step 3 — Create the App Runner service (`apprunner.json`)

```json
{
  "ServiceName": "task-manager-api",
  "SourceConfiguration": {
    "ImageRepository": {
      "ImageIdentifier": "<account-id>.dkr.ecr.<region>.amazonaws.com/task-manager-api:latest",
      "ImageRepositoryType": "ECR",
      "ImageConfiguration": {
        "Port": "8000",
        "RuntimeEnvironmentSecrets": {
          "SECRET_KEY": "arn:aws:secretsmanager:<region>:<account-id>:secret:prod/task-manager/SECRET_KEY"
        },
        "StartCommand": "gunicorn main:app -w 4 -k uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000"
      }
    },
    "AutoDeploymentsEnabled": true
  },
  "InstanceConfiguration": {
    "Cpu": "1 vCPU",
    "Memory": "2 GB"
  },
  "HealthCheckConfiguration": {
    "Protocol": "HTTP",
    "Path": "/",
    "Interval": 10,
    "Timeout": 5,
    "HealthyThreshold": 1,
    "UnhealthyThreshold": 3
  }
}
```

#### Step 4 — Deploy

```bash
aws apprunner create-service --cli-input-json file://apprunner.json
```

App Runner returns a public HTTPS URL in seconds. With `AutoDeploymentsEnabled: true`, every new image pushed to ECR triggers an automatic rolling deployment.

#### Step 5 — Update after code changes

```bash
# Build and push new image — App Runner deploys automatically
docker build -t task-manager-api .
docker push <account-id>.dkr.ecr.<region>.amazonaws.com/task-manager-api:latest
```

> **Or** trigger a manual deployment:
> ```bash
> aws apprunner start-deployment --service-arn <service-arn>
> ```

#### ECS Fargate vs App Runner — when to choose which

| | ECS Fargate | App Runner |
|---|---|---|
| **Setup complexity** | Medium (VPC, ALB, task def) | Very low (one JSON file) |
| **Control** | Full (networking, scaling policies) | Limited (managed by AWS) |
| **WebSocket support** | ✅ Full | ⚠️ Limited (60s idle timeout) |
| **Custom VPC / RDS** | ✅ Native | ✅ Via VPC connector |
| **Scale to zero** | ❌ | ✅ |
| **Best for** | Production APIs with RDS, fine-grained control | Quick deploys, internal tools, MVPs |

---

### 8. Production checklist

- [ ] `SECRET_KEY` loaded from environment variable, not source code
- [ ] In-memory `db` and `fake_users` replaced with a real database (PostgreSQL / MySQL)
- [ ] Database migrations managed with **Alembic**
- [ ] `DEBUG` / `--reload` disabled
- [ ] HTTPS enforced via Nginx or a load balancer
- [ ] CORS origins locked down (`allow_origins` set to specific domains)
- [ ] Rate limiting enabled on `/auth/token`
- [ ] Structured logging configured (JSON logs for aggregators like Datadog / CloudWatch)
- [ ] Health check endpoint monitored by your platform
- [ ] CI pipeline runs `pytest` on every push
