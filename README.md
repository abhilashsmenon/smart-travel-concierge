# Smart Travel Concierge

An autonomous AI travel agent built with the **Google Agent Development Kit (ADK)** and **Google Cloud Platform**. The Smart Travel Concierge helps travelers explore destinations, generate AI photos and video previews, query real-time weather and currency conversions, discover local attractions via Google Maps, and manage personalized travel itineraries with cross-session Memory Bank persistence.

![Smart Travel Concierge Demo](./demo.gif)

---

## 🌟 Key Features & Integrated Services

This codebase implements the following capabilities and Google Cloud integrations:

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

### 🎨 Adaptive Web UI (A2UI v0.8) & Custom Chat Frontend
- **A2UI Schema Manager & Basic Catalog**: Generates rich interactive UI surfaces (cards, buttons, text nodes, images) streamed directly via agent callbacks (`a2ui_utils.py`).
- **FastAPI Proxy & Plain Chat UI**: Modern, teal-accented web interface built with Vanilla CSS and FastAPI (`frontend/`), featuring clickable example prompt chips, image lightbox modal, and one-click copy-to-clipboard functionality.

---

## 🏗️ Architecture & Project Structure

```
smart-travel-concierge/
├── app/
│   ├── agent.py               # Main ADK Root Agent, tools, and Memory Bank integration
│   ├── a2ui_utils.py          # A2UI Basic Catalog schema renderer and callback context
│   └── fast_api_app.py        # ADK FastAPI wrapper for agent execution
├── frontend/
│   ├── main.py                # Lightweight FastAPI proxy connecting UI to Agent Engine
│   └── static/
│       └── index.html         # Plain Chat UI with teal rebranding & A2UI renderer
├── agents-cli-manifest.yaml   # Agent CLI deployment manifest
├── deployment_metadata.json   # Deployed Agent Runtime metadata and resource IDs
├── record_demo.py             # Playwright automated demo recording script
└── demo.gif                   # Looping demo animation of the Smart Travel Concierge
```

---

## 🚀 Setup & Local Execution

Follow these steps to run the Smart Travel Concierge frontend and agent locally:

### 1. Prerequisites
- Python 3.10+ installed
- Google Cloud SDK (`gcloud`) authenticated to your GCP project
- `uv` package manager installed (`pip install uv`)

### 2. Environment Setup
Set your target GCP Project ID and Agent Engine Resource Name in your environment:

```bash
export PROJECT_ID="qwiklabs-gcp-01-6a3970b3bb60"
export LOCATION="us-east1"
export AGENT_DIRECTORY="app"
export AGENT_ENGINE_RESOURCE_NAME="projects/88144354193/locations/us-east1/reasoningEngines/4744746716597583872"
```

### 3. Install Dependencies
Install the frontend proxy dependencies:

```bash
cd frontend
uv pip install -r requirements.txt
```

### 4. Start the Local Frontend Server
Launch the FastAPI chat proxy locally on port 8080:

```bash
export PORT=8080
uv run python main.py
```

Once running, navigate your web browser to `http://localhost:8080` (or the local port exposed by your environment).

---

## ☁️ Deployment

### Deploying Agent to Agent Runtime
To deploy or update the agent on Google Cloud Agent Platform (Vertex AI Reasoning Engine):

```bash
agents-cli deploy \
  --project $PROJECT_ID \
  --region $LOCATION \
  --service-name simple-agent \
  --no-confirm-project
```

### Deploying Frontend to Cloud Run
To deploy the plain chat UI frontend service to Cloud Run:

```bash
gcloud run deploy smart-travel-frontend \
  --source ./frontend \
  --region $LOCATION \
  --set-env-vars AGENT_ENGINE_RESOURCE_NAME=$AGENT_ENGINE_RESOURCE_NAME,AGENT_DIRECTORY=$AGENT_DIRECTORY \
  --allow-unauthenticated
```
