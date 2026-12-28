# JXE JWT OB56 API

Lightweight Flask and Gevent service for generating Free Fire (OB56) JWT session tokens from guest credentials or OAuth access tokens.

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square)
![Flask](https://img.shields.io/badge/Flask-3.1.1-000000?style=flat-square)
![Gevent](https://img.shields.io/badge/Gevent-25.5.1-00A98F?style=flat-square)
![Protocol](https://img.shields.io/badge/Target-OB56%20(1.135.4)-2563EB?style=flat-square)

---

## Overview

This service exposes an HTTP API built on **Flask**, **Gevent**, **Protocol Buffers**, **AES-CBC encryption**, and **PyJWT** (with a Base64 fallback decoder). It supports both full guest credential login (`uid` + `password`) and direct `access_token` + `open_id` exchange against the OB56 `MajorLogin` endpoint.

### Key Capabilities

- **Guest OAuth & MajorLogin Flow:** Exchanges guest `uid` and `password` for `open_id` and `access_token`, builds the OB56 protobuf payload, encrypts via AES-CBC, and retrieves the game JWT.
- **Direct Access Token Exchange:** Accepts an existing `access_token` and `open_id` to skip OAuth and obtain a fresh JWT directly.
- **Retry & Connection Pooling:** Uses a shared `requests.Session` with HTTP connection pooling and automatic `MajorLogin` retries (up to 3 attempts).
- **Fast JSON Serialization:** Uses `orjson` when installed, falling back cleanly to the standard library `json` module.
- **Serverless & WSGI Ready:** Configured for both local/Gunicorn execution (`app.py`) and Vercel deployment (`vercel.json`).

---

## Architecture Flow

```text
Client HTTP GET
   |
   +---> /token or /login (uid, password)
   |        |
   |        +---> Garena OAuth (/oauth/guest/token/grant) ---> open_id, access_token
   |
   +---> /access-jwt (open_id, access_token)
            |
            v
   Build OB56 Protobuf Payload ---> AES-CBC Encrypt ---> POST /MajorLogin (retry x3)
                                                              |
                                                              v
                                                 Strip Prefix + Decode Protobuf
                                                              |
                                                              v
                                                    Decode JWT ---> JSON Response
```

---

## API Reference

**Base URL**

- Local: `http://127.0.0.1:1080`
- Production: `https://YOUR_DOMAIN`

### 1. Guest Login to JWT

`GET /token` (alias: `GET /login`)

Authenticates guest credentials through OAuth and performs `MajorLogin` to return a JWT and decoded account metadata.

**Query Parameters**

| Parameter | Required | Description |
|---|---|---|
| `uid` | Yes | Guest account UID |
| `password` | Yes | Guest account password |

**Example Request**

```bash
curl "https://YOUR_DOMAIN/token?uid=YOUR_UID&password=YOUR_PASSWORD"
```

**Success Response (`200 OK`)**

```json
{
  "account_id": 19469625971,
  "account_name": "PLAYER_NAME",
  "open_id": "OPEN_ID",
  "access_token": "ACCESS_TOKEN",
  "platform": 4,
  "region": "BD",
  "status": "success",
  "token": "JWT_TOKEN"
}
```

**Error Response (`400 Bad Request`)**

```json
{
  "status": "failed",
  "message": "Missing uid or password"
}
```

---

### 2. Access Token to JWT

`GET /access-jwt`

Generates a JWT directly from an existing `open_id` and `access_token` without calling the OAuth grant endpoint.

**Query Parameters**

| Parameter | Required | Description |
|---|---|---|
| `open_id` | Yes | Account OpenID |
| `access_token` | Yes | Valid OAuth access token |

**Example Request**

```bash
curl "https://YOUR_DOMAIN/access-jwt?open_id=YOUR_OPEN_ID&access_token=YOUR_ACCESS_TOKEN"
```

**Success Response (`200 OK`)**

```json
{
  "account_id": 19469625971,
  "account_name": "PLAYER_NAME",
  "open_id": "OPEN_ID",
  "access_token": "ACCESS_TOKEN",
  "platform": 4,
  "region": "BD",
  "status": "success",
  "token": "JWT_TOKEN"
}
```

---

### 3. Version Information

`GET /version`

Returns the active login host, OB release tag, and client version configured in `app.py`.

**Example Request**

```bash
curl "https://YOUR_DOMAIN/version"
```

**Response (`200 OK`)**

```json
{
  "login_url": "https://loginbp.ppmainecoonghj.com",
  "ob_version": "OB56",
  "client_version": "1.135.4"
}
```

---

### 4. Health Check

`GET /` (alias: `GET /health`)

Verifies service availability and reports active version configuration and JWT decoder status.

**Example Request**

```bash
curl "https://YOUR_DOMAIN/health"
```

**Response (`200 OK`)**

```json
{
  "status": "ok",
  "login_url": "https://loginbp.ppmainecoonghj.com",
  "ob_version": "OB56",
  "client_version": "1.135.4",
  "jwt_decode": true
}
```

---

## Project Structure

```text
JWT-OB55-main/
├── app.py              # Flask application, OAuth/MajorLogin logic, and routes
├── my_pb2.py           # Generated protobuf definitions
├── output_pb2.py       # Generated response protobuf definitions
├── requirements.txt    # Python package dependencies
├── vercel.json         # Vercel serverless routing configuration
└── README.md           # Project documentation
```

---

## Getting Started

### Prerequisites

- Python 3.10 or higher
- `pip` package manager

### Installation

```bash
python -m venv venv
# Windows
venv\Scripts\activate
# Linux / macOS
source venv/bin/activate

pip install -r requirements.txt
```

### Running Locally

```bash
python app.py
```

The server listens on `http://0.0.0.0:1080`.

---

## Production Deployment

### Gunicorn with Gevent

```bash
gunicorn -k gevent -w 4 --worker-connections 1000 --max-requests 10000 --max-requests-jitter 1000 app:app
```

### Vercel

The repository includes `vercel.json` targeting `app.py` via `@vercel/python`. Deploy directly with the Vercel CLI or connect the repository in the Vercel dashboard.

---

## Dependencies

- `Flask==3.1.1`
- `requests==2.32.4`
- `gevent==25.5.1`
- `pycryptodome==3.23.0`
- `PyJWT==2.10.1`
- `protobuf==6.31.1`
- `orjson==3.11.0`
- `gunicorn==23.0.0`

---

## Security Guidelines

- Do not commit live guest passwords, access tokens, JWTs, or private keys to version control.
- Serve production deployments behind HTTPS with appropriate rate limiting and access controls.
- Keep `__pycache__/`, `.env`, and virtual environment directories excluded via `.gitignore`.

## Disclaimer

This software is intended solely for authorized development, testing, and integration workflows. Users are responsible for complying with all applicable terms of service and regulations.
