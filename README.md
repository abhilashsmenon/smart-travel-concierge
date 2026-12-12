# Smart Travel Concierge

Planning a trip to Japan? Check the weather in Tokyo,
discover traditional inns in Kyoto, and generate a video
preview of Tokyo Tower at night — all in one conversation.

![Smart Travel Concierge chat showing a travel planning conversation](./demo.gif)

Built with **Google ADK**, **Vertex AI**, and **Google Maps**,
with persistent memory to personalize future conversations.

[How it works](#how-it-works) · [Run the frontend](#run-the-frontend-locally) · [Deployment](#deployment)

## How it works

> “I’m staying near Tokyo Station. What can I visit nearby if it rains?”

The agent can look up the forecast, locate the station and search for nearby places. A follow-up request for a visual preview uses a different tool. Weather and place details come from external services, while generated pictures and clips are illustrations.

```mermaid
flowchart TD
    UI[Chat in the browser] --> Proxy[FastAPI proxy]
    Proxy --> Agent[Google ADK agent]
    Agent <--> Memory[Vertex AI Memory Bank]
    Agent <--> Catalog[Firestore destination catalog]
    Agent --> Live[Maps, weather and currency tools]
    Agent --> Media[Image and video generation]
    Media --> Store[Cloud Storage]
```

| Traveler’s request | What the agent uses |
| --- | --- |
| “Find a quiet place in Kyoto within my budget.” | Firestore filters destinations by keyword, country, category or budget. Memory Bank can supply previously saved preferences. |
| “What’s near my hotel?” | Google Maps converts the address to coordinates. Places searches the surrounding area. |
| “Will it rain tomorrow? What’s ¥8,000 in dollars?” | Open-Meteo supplies forecasts. Separate tools handle exchange rates and local time. |
| “Show me Tokyo Tower at night.” | Vertex AI generates an image or a short video and returns a link to the stored result. |

**Demo data and visibility.** The media tools return public Cloud Storage links. Use fictional trip details when trying them. Memory Bank can retain travel preferences across sessions.

## Explore the code

- [The agent](./app/agent.py) handles tool selection, destination lookups and memory.
- [Interface callbacks](./app/a2ui_utils.py) turn agent responses into cards, images and buttons for the A2UI renderer.
- [Agent API](./app/fast_api_app.py) wraps the agent in FastAPI. The [frontend proxy](./frontend/main.py) connects the [chat page](./frontend/static/index.html) to Agent Engine.
- [Demo recording](./record_demo.py) uses Playwright to run the example conversation.

<details>
<summary>Tool names and model configuration</summary>

### 🧠 Cross-Session Memory Bank (`google.adk.memory`)
- **Vertex AI Memory Bank Service**: Automatically extracts and retains user travel preferences, budget constraints, preferred travel styles, and past itineraries across chat sessions using `VertexAiMemoryBankService`.
- **Preload Memory Tool**: Injects stored user memories directly into the agent's prompt context on session start.

### 🗄️ Firestore Destination Catalog (`google.cloud.firestore`)
- **Destination Search & Filtering**: Queries the Firestore `destinations` collection by keyword, country, travel category, or maximum budget (`search_destinations`).
- **Destination Details**: Retrieves complete record information for specific destinations (`get_destination_details`).
- **Destination Cataloging**: Adds new travel destinations and itineraries directly into Firestore (`add_destination`).

### 🖼️ AI Media Generation & Public GCS Storage (`google.cloud.storage`)
- **Imagen 3 Photo Generation**: Generates high-resolution travel photography on Vertex AI (`imagen-3.0-generate-002`), saves local artifacts for playground inspection, and uploads raw bytes directly to a public Cloud Storage bucket (`generate_destination_image`).
- **Google Omni Video Generation**: Generates short travel video clips using `gemini-omni-flash-preview` in the `global` location via the Vertex AI Interactions API, saving session artifacts and returning public HTTPS GCS URLs (`generate_destination_video`).

### 🗺️ Google Maps Platform APIs
- **Geocoding API**: Converts street addresses, landmarks, or city names into latitude/longitude geographic coordinates (`geocode_address`).
- **Places API (New)**: Discovers nearby points of interest, luxury dining, hotels, or cultural attractions given coordinates and a search radius (`find_nearby_places`).

### 🌦️ Real-Time Travel Utilities
- **Live Weather**: Fetches current weather conditions and multi-day forecasts via Open-Meteo API (`fetch_live_weather`).
- **Currency Conversion**: Converts travel costs between global currencies using live exchange rates (`convert_currency`).
- **World Clock & Timezones**: Calculates local time and timezone offsets for global destinations (`get_current_time`).

</details>

## Run the frontend locally

These commands run the chat interface on your machine. It connects to an agent already deployed in Google Cloud. You can watch the demo above without a cloud account.

### 1. Check prerequisites

- Python 3.10 or newer and `uv` installed
- Google Cloud SDK (`gcloud`) authenticated to your project
- Access to a deployed Agent Engine resource and the services you plan to use

### 2. Set your environment

In a Bash shell on macOS, Linux or WSL at the repository root, replace each placeholder with your own values. Use the full resource name from your deployment and the region that contains it.

```bash
export PROJECT_ID="YOUR_PROJECT_ID"
export LOCATION="YOUR_REGION"
export AGENT_DIRECTORY="app"
export AGENT_ENGINE_RESOURCE_NAME="projects/YOUR_PROJECT_NUMBER/locations/${LOCATION}/reasoningEngines/YOUR_ENGINE_ID"
```

### 3. Start the chat interface

```bash
cd frontend
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
export PORT=8080
python main.py
```

Open [localhost on port 8080](http://localhost:8080) and try asking for the weather in Tokyo.

## Deployment

Run each example from the **repository root** with the project and region set in your shell. Review the [agent manifest](./agents-cli-manifest.yaml) and replace any lab-specific settings before deploying. Cloud services may incur charges.

### Agent Engine

With `agents-cli` installed, deploy or update the agent in your own project.

```bash
agents-cli deploy \
  --project $PROJECT_ID \
  --region $LOCATION \
  --service-name simple-agent \
  --no-confirm-project
```

After deployment, set `AGENT_ENGINE_RESOURCE_NAME` to the resource name returned for your agent.

### Cloud Run frontend

This example allows **public access** to the frontend. Review access, usage limits and media visibility before running it.

```bash
gcloud run deploy smart-travel-frontend \
  --project "$PROJECT_ID" \
  --source ./frontend \
  --region $LOCATION \
  --set-env-vars AGENT_ENGINE_RESOURCE_NAME=$AGENT_ENGINE_RESOURCE_NAME,AGENT_DIRECTORY=$AGENT_DIRECTORY \
  --allow-unauthenticated
```
