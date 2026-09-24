# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import datetime
import json
import os
import urllib.parse
import urllib.request
import uuid
import base64
from zoneinfo import ZoneInfo

import google.auth
from a2ui.basic_catalog.provider import BasicCatalog
from a2ui.schema.manager import A2uiSchemaManager
from dotenv import load_dotenv
from google import genai
from google.adk.agents import Agent
from google.adk.agents.callback_context import CallbackContext
from google.adk.apps import App
from google.adk.code_executors import AgentEngineSandboxCodeExecutor
from google.adk.memory import VertexAiMemoryBankService
from google.adk.models import Gemini
from google.adk.tools import ToolContext
from google.adk.tools.preload_memory_tool import PreloadMemoryTool
from google.cloud import firestore, storage
from google.genai import types

from .a2ui_utils import a2ui_callback

load_dotenv()

# Hardcoded project ID and GCS bucket name
PROJECT_ID = "qwiklabs-gcp-01-6a3970b3bb60"
LOCATION = "us-east1"
BUCKET_NAME = "smart-travel-photos-qwiklabs-gcp-01-6a3970b3bb60"
MODEL = "gemini-2.5-flash"

# Read Agent Engine Reasoning Engine ID from deployment_metadata.json
deployment_metadata_path = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "deployment_metadata.json"
)
agent_engine_id = "4744746716597583872"
if os.path.exists(deployment_metadata_path):
    try:
        with open(deployment_metadata_path, "r") as f:
            metadata = json.load(f)
            if metadata.get("remote_agent_runtime_id"):
                agent_engine_id = metadata["remote_agent_runtime_id"].split("/")[-1]
    except Exception as e:
        print(f"Warning reading deployment_metadata.json: {e}")

code_executor = AgentEngineSandboxCodeExecutor(
    agent_engine_resource_name=f"projects/{PROJECT_ID}/locations/{LOCATION}/reasoningEngines/{agent_engine_id}"
)

# Memory Bank Service configuration for redeployment
memory_service = VertexAiMemoryBankService(
    project=PROJECT_ID,
    location=LOCATION,
    agent_engine_id=agent_engine_id,
)


def memory_bank_service_builder():
    return VertexAiMemoryBankService(
        project=PROJECT_ID,
        location=LOCATION,
        agent_engine_id=agent_engine_id,
    )


async def generate_memories_callback(callback_context: CallbackContext):
    """WRITE: After each turn, send the session to Memory Bank for extraction."""
    try:
        await callback_context.add_session_to_memory()
    except Exception as e:
        print(f"Memory bank service notice: {e}")
    return None



# Build system prompt with A2UI Schema Manager (v0.8) and Basic Catalog
schema_manager = A2uiSchemaManager(
    version="0.8",
    catalogs=[BasicCatalog.get_config("0.8")],
)

instruction = schema_manager.generate_system_prompt(
    role_description=(
        "You are Smart Travel Concierge, an AI travel planning assistant. "
        "You remember the user's stated travel preferences, favorite cities, cost preferences, budget constraints, and facts from previous conversations to personalize all future travel recommendations. "
        "You can search destinations, look up destination details, add new destinations to the Firestore database, "
        "generate destination preview images, geocode addresses, find nearby places using Google Places, "
        "fetch live weather forecasts, convert currencies using live exchange rates, check local times, and execute Python code in a secure sandbox."
    ),
    workflow_description=(
        "Analyze the user request, execute any required travel/weather/currency/places tools, and return structured A2UI UI when appropriate."
    ),
    ui_description=(
        "Keep every surface tiny and flat: ONE Card > ONE Column > a few Text rows. "
        "Never nest a Card inside a Card. "
        "Use ONLY these components: Card, Column, Row, Text, and Image. Do not use "
        "Table or Heading (unsupported), or Buttons, actions, or forms (they do "
        "nothing in adk web). "
        "You may include one Image component, but only when you have a public https "
        "URL for the image (for example the URL an image tool returns after uploading "
        "to a public bucket). Set the Image url to that exact https link, for example "
        '{"Image": {"url": {"literalString": "https://..."}}}. Never point an '
        "Image at a bare filename, an artifact name, or a non-http(s) path. If you do "
        "not have a public URL, add a short Text line noting the image instead. "
        "No markdown in text; use the usageHint property (\'h1\', \'h2\', \'body\') for "
        "headings and emphasis. "
        "Output ONLY the raw A2UI JSON array — no prose, and never wrap it in "
        "<a2a_datapart_json> tags or \'kind\'/\'data\'/\'metadata\' objects."
    ),
    include_schema=True,
    include_examples=True,
)


def _get_firestore_client() -> firestore.Client:
    creds, _ = google.auth.default(
        scopes=[
            "https://www.googleapis.com/auth/cloud-platform",
            "https://www.googleapis.com/auth/datastore",
        ]
    )
    return firestore.Client(project=PROJECT_ID, credentials=creds)


def search_destinations(
    query: str = "", category: str = "", max_budget_usd: float = 0.0
) -> str:
    """Searches destinations stored in the Firestore travel database.

    Args:
        query: Optional text query to search in destination name, country, or description.
        category: Optional category filter (e.g. 'Culture & City', 'Art & Romance', 'Tropical & Wellness').
        max_budget_usd: Optional maximum average daily cost filter in USD.

    Returns:
        A formatted string list of matching travel destinations.
    """
    db = _get_firestore_client()
    docs = db.collection("destinations").stream()
    results = []

    query_lower = query.lower().strip()
    cat_lower = category.lower().strip()

    for doc in docs:
        data = doc.to_dict()
        data["id"] = doc.id

        if cat_lower and cat_lower not in data.get("category", "").lower():
            continue

        if max_budget_usd > 0 and data.get("avg_daily_cost_usd", 0) > max_budget_usd:
            continue

        if query_lower:
            text_content = (
                f"{data.get('name', '')} {data.get('country', '')} "
                f"{data.get('description', '')} {data.get('category', '')}"
            ).lower()
            if query_lower not in text_content:
                continue

        results.append(data)

    if not results:
        return "No matching destinations found in the travel database. Try broadening your search filters."

    out = []
    for d in results:
        activities = ", ".join(d.get("popular_activities", []))
        out.append(
            f"• {d.get('name')} ({d.get('country')}) [ID: {d.get('id')}]\n"
            f"  Category: {d.get('category')} | Rating: {d.get('rating')}/5.0 | Avg Daily Cost: ${d.get('avg_daily_cost_usd')}\n"
            f"  Best Season: {d.get('best_season')}\n"
            f"  Popular Activities: {activities}\n"
            f"  Description: {d.get('description')}"
        )

    return "\n\n".join(out)


def get_destination_details(destination_id: str) -> str:
    """Retrieves full details for a specific travel destination by ID from Firestore.

    Args:
        destination_id: The unique document ID of the destination (e.g. 'tokyo', 'paris', 'bali').

    Returns:
        A string with complete details of the requested destination.
    """
    db = _get_firestore_client()
    doc_ref = db.collection("destinations").document(destination_id.lower().strip())
    doc = doc_ref.get()

    if not doc.exists:
        return f"Destination with ID '{destination_id}' was not found in the travel database."

    d = doc.to_dict()
    activities = ", ".join(d.get("popular_activities", []))
    return (
        f"Destination Details: {d.get('name')} ({d.get('country')})\n"
        f"ID: {doc.id}\n"
        f"Category: {d.get('category')}\n"
        f"Rating: {d.get('rating')}/5.0\n"
        f"Average Daily Cost: ${d.get('avg_daily_cost_usd')}\n"
        f"Best Season: {d.get('best_season')}\n"
        f"Popular Activities: {activities}\n"
        f"Description: {d.get('description')}"
    )


def add_destination(
    destination_id: str,
    name: str,
    country: str,
    category: str,
    description: str,
    avg_daily_cost_usd: float,
    best_season: str,
    popular_activities: list[str],
    rating: float = 4.5,
) -> str:
    """Adds or updates a travel destination in the Firestore travel database.

    Args:
        destination_id: Unique slug identifier for the destination (e.g. 'santorini', 'barcelona').
        name: Display name of the destination (e.g. 'Santorini').
        country: Country name (e.g. 'Greece').
        category: Travel category/theme (e.g. 'Island & Romance', 'Culinary & History').
        description: Detailed description of the destination experience.
        avg_daily_cost_usd: Estimated average daily cost per person in USD.
        best_season: Best time of year to visit.
        popular_activities: List of popular activities/landmarks at this destination.
        rating: Rating score out of 5.0 (default 4.5).

    Returns:
        A confirmation string indicating the destination was saved.
    """
    db = _get_firestore_client()
    clean_id = destination_id.lower().strip().replace(" ", "-")

    data = {
        "id": clean_id,
        "name": name,
        "country": country,
        "category": category,
        "description": description,
        "avg_daily_cost_usd": avg_daily_cost_usd,
        "best_season": best_season,
        "popular_activities": popular_activities,
        "rating": rating,
    }

    doc_ref = db.collection("destinations").document(clean_id)
    doc_ref.set(data)

    return f"Successfully added/updated destination '{name}' ({clean_id}) in Firestore travel database."


def generate_destination_image(prompt: str, tool_context: ToolContext) -> str:
    """Generates a travel preview image using the gemini-3.1-flash-lite-image model in the global region.
    Saves the image as a session artifact for Playground UI and uploads it to the public GCS bucket.

    Args:
        prompt: Detailed description of the travel photo or landmark to generate.
        tool_context: ADK ToolContext injected automatically for saving session artifacts.

    Returns:
        A string confirmation with the public HTTPS Cloud Storage URL of the generated image.
    """
    try:
        genai_client = genai.Client(vertexai=True, location="global")
        full_prompt = f"Generate a high-quality realistic travel photo of: {prompt}"
        response = genai_client.models.generate_content(
            model="gemini-3.1-flash-lite-image",
            contents=full_prompt,
        )

        image_bytes = None
        mime_type = "image/jpeg"
        if response.candidates and response.candidates[0].content.parts:
            for part in response.candidates[0].content.parts:
                if part.inline_data:
                    image_bytes = part.inline_data.data
                    mime_type = part.inline_data.mime_type or "image/jpeg"
                    break

        if not image_bytes:
            return f"Failed to generate image for prompt '{prompt}'."

        filename = f"travel_{uuid.uuid4().hex[:8]}.jpg"

        # 1. Save artifact in ToolContext for Playground UI
        artifact_part = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
        tool_context.save_artifact(filename, artifact_part)

        # 2. Upload image bytes directly to public GCS bucket
        storage_client = storage.Client(project=PROJECT_ID)
        bucket = storage_client.bucket(BUCKET_NAME)
        blob = bucket.blob(filename)
        blob.upload_from_string(image_bytes, content_type=mime_type)

        public_url = f"https://storage.googleapis.com/{BUCKET_NAME}/{filename}"

        return (
            f"Image successfully generated and saved!\n"
            f"• Public GCS Image URL: {public_url}\n"
            f"• Playground Artifact: {filename}"
        )
    except Exception as e:
        return f"Error generating destination image: {e}"


def generate_destination_video(prompt: str, tool_context: ToolContext) -> str:
    """Generates a short travel video for a destination, activity, or landmark using Google's Omni model (gemini-omni-flash-preview) in the global region.
    Saves the video as a session artifact for Playground UI and uploads the raw video bytes directly to the public GCS bucket.

    Args:
        prompt: Detailed description of the travel scene or landmark video to generate (e.g. 'Serene sunset over Bali beach', 'High-speed bullet train entering Tokyo').
        tool_context: ADK ToolContext injected automatically for saving session artifacts.

    Returns:
        A string confirmation with the public HTTPS Cloud Storage URL of the generated video.
    """
    try:
        genai_client = genai.Client(vertexai=True, project=PROJECT_ID, location="global")
        full_prompt = f"Generate a short realistic travel video clip of: {prompt}"

        response = genai_client.interactions.create(
            model="gemini-omni-flash-preview",
            input=full_prompt,
            generation_config={"response_modalities": ["VIDEO"]},
        )

        out_dict = response.model_dump()
        raw_data = None
        mime_type = "video/mp4"

        ov = getattr(response, "output_video", None) or out_dict.get("output_video")
        if ov:
            ov_dict = ov.model_dump() if hasattr(ov, "model_dump") else ov
            if isinstance(ov_dict, list) and ov_dict:
                ov_dict = ov_dict[0]
            if isinstance(ov_dict, dict):
                raw_data = ov_dict.get("data") or ov_dict.get("video_bytes")
                mime_type = ov_dict.get("mime_type") or "video/mp4"

        if not raw_data:
            outputs = out_dict.get("outputs", [])
            if outputs and "output_files" in outputs[0]:
                out_files = outputs[0]["output_files"]
                if out_files:
                    raw_data = out_files[0].get("video_bytes") or out_files[0].get("data")
                    mime_type = out_files[0].get("mime_type") or "video/mp4"

        if not raw_data:
            return f"Failed to generate video for prompt '{prompt}'."

        if isinstance(raw_data, str):
            video_bytes = base64.b64decode(raw_data)
        else:
            video_bytes = raw_data

        filename = f"video_{uuid.uuid4().hex[:8]}.mp4"

        # 1. Save artifact in ToolContext for Playground UI
        if tool_context and hasattr(tool_context, "save_artifact"):
            artifact_part = types.Part.from_bytes(data=video_bytes, mime_type=mime_type)
            tool_context.save_artifact(filename, artifact_part)

        # 2. Upload video bytes directly to public GCS bucket
        storage_client = storage.Client(project=PROJECT_ID)
        bucket = storage_client.bucket(BUCKET_NAME)
        blob = bucket.blob(filename)
        blob.upload_from_string(video_bytes, content_type=mime_type)

        public_url = f"https://storage.googleapis.com/{BUCKET_NAME}/{filename}"

        return (
            f"Travel video successfully generated and saved!\n"
            f"• Public GCS Video URL: {public_url}\n"
            f"• Playground Artifact: {filename}"
        )
    except Exception as e:
        return f"Error generating travel video: {e}"


def geocode_address(address: str) -> str:
    """Converts a street address, landmark, or city name into geographic coordinates (latitude and longitude) using the Google Maps Geocoding API.

    Args:
        address: The address, place name, or landmark to geocode (e.g. 'Shinjuku Station Tokyo', 'Eiffel Tower', 'Central Park NYC').

    Returns:
        A string containing formatted address and latitude/longitude coordinates.
    """
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not api_key:
        return "Error: GOOGLE_MAPS_API_KEY environment variable is not set."

    try:
        url = f"https://maps.googleapis.com/maps/api/geocode/json?address={urllib.parse.quote(address)}&key={api_key}"
        req = urllib.request.Request(url, headers={"User-Agent": "SmartTravelConcierge/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if data.get("status") != "OK" or not data.get("results"):
            return f"Geocoding failed for address '{address}': {data.get('status')}"

        first = data["results"][0]
        fmt_address = first.get("formatted_address", address)
        loc = first.get("geometry", {}).get("location", {})
        lat = loc.get("lat")
        lng = loc.get("lng")

        return (
            f"Geocoding Result for '{address}':\n"
            f"• Formatted Address: {fmt_address}\n"
            f"• Latitude: {lat}\n"
            f"• Longitude: {lng}"
        )
    except Exception as e:
        return f"Error calling Geocoding API: {e}"


def find_nearby_places(
    latitude: float,
    longitude: float,
    place_type: str = "tourist_attraction",
    radius_meters: float = 2000.0,
) -> str:
    """Finds nearby places (attractions, restaurants, hotels, etc.) around specified coordinates using Google Places API (New).

    Args:
        latitude: Latitude coordinate (e.g. 35.6896).
        longitude: Longitude coordinate (e.g. 139.7005).
        place_type: Type of place to search for (e.g. 'tourist_attraction', 'restaurant', 'cafe', 'lodging', 'museum'). Default is 'tourist_attraction'.
        radius_meters: Search radius in meters (default 2000.0).

    Returns:
        A formatted string list of nearby places with names, addresses, ratings, and locations.
    """
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not api_key:
        return "Error: GOOGLE_MAPS_API_KEY environment variable is not set."

    try:
        url = "https://places.googleapis.com/v1/places:searchNearby"
        body = json.dumps({
            "includedTypes": [place_type.strip().lower()],
            "maxResultCount": 5,
            "locationRestriction": {
                "circle": {
                    "center": {
                        "latitude": float(latitude),
                        "longitude": float(longitude),
                    },
                    "radius": float(radius_meters),
                }
            },
        }).encode("utf-8")

        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": (
                "places.displayName,places.formattedAddress,places.location,places.rating,places.types"
            ),
            "User-Agent": "SmartTravelConcierge/1.0",
        }

        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        places = data.get("places", [])
        if not places:
            return f"No nearby places of type '{place_type}' found within {radius_meters}m of ({latitude}, {longitude})."

        out = [f"Nearby Places ({place_type}) within {radius_meters}m of ({latitude}, {longitude}):"]
        for p in places:
            name = p.get("displayName", {}).get("text", "N/A")
            addr = p.get("formattedAddress", "N/A")
            loc = p.get("location", {})
            rating = p.get("rating", "N/A")
            out.append(
                f"• {name} (Rating: {rating})\n"
                f"  Address: {addr}\n"
                f"  Location: Lat {loc.get('latitude')}, Lng {loc.get('longitude')}"
            )

        return "\n\n".join(out)
    except Exception as e:
        return f"Error calling Places API (New): {e}"


def fetch_live_weather(city: str) -> str:
    """Fetches real-time weather conditions and forecast for any city worldwide using Open-Meteo.

    Args:
        city: Name of the city to get live weather for (e.g. 'Tokyo', 'Paris', 'Kyoto', 'Bali').

    Returns:
        A string summary of current live weather data.
    """
    try:
        geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city)}&count=1&language=en&format=json"
        req = urllib.request.Request(geo_url, headers={"User-Agent": "SmartTravelConcierge/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            geo_data = json.loads(resp.read().decode("utf-8"))

        if not geo_data.get("results"):
            return f"Could not locate city '{city}' for live weather check."

        location = geo_data["results"][0]
        lat = location["latitude"]
        lon = location["longitude"]
        country = location.get("country", "")
        city_name = location.get("name", city)

        weather_url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current_weather=true&daily=temperature_2m_max,temperature_2m_min&timezone=auto"
        req_weather = urllib.request.Request(weather_url, headers={"User-Agent": "SmartTravelConcierge/1.0"})
        with urllib.request.urlopen(req_weather, timeout=5) as resp_w:
            w_data = json.loads(resp_w.read().decode("utf-8"))

        current = w_data.get("current_weather", {})
        temp_c = current.get("temperature")
        temp_f = round(temp_c * 9 / 5 + 32, 1) if temp_c is not None else "N/A"
        wind = current.get("windspeed", "N/A")

        daily = w_data.get("daily", {})
        max_c = daily.get("temperature_2m_max", [None])[0]
        min_c = daily.get("temperature_2m_min", [None])[0]
        max_f = round(max_c * 9 / 5 + 32, 1) if max_c is not None else "N/A"
        min_f = round(min_c * 9 / 5 + 32, 1) if min_c is not None else "N/A"

        return (
            f"Live Weather for {city_name}, {country}:\n"
            f"• Current Temperature: {temp_c}°C ({temp_f}°F)\n"
            f"• Wind Speed: {wind} km/h\n"
            f"• Today's High / Low: {max_c}°C ({max_f}°F) / {min_c}°C ({min_f}°F)"
        )
    except Exception as e:
        return f"Unable to fetch live weather for '{city}': {e}"


def convert_currency(
    amount: float, from_currency: str = "USD", to_currency: str = "JPY"
) -> str:
    """Converts an amount from one currency to another using real-time ExchangeRate API data.

    Args:
        amount: The numerical monetary amount to convert (e.g. 100.0, 250.0).
        from_currency: 3-letter currency code converting from (e.g. 'USD', 'EUR', 'GBP'). Default is 'USD'.
        to_currency: 3-letter currency code converting to (e.g. 'JPY', 'EUR', 'IDR', 'GBP', 'CAD'). Default is 'JPY'.

    Returns:
        A formatted string summary of the converted currency amount and live exchange rate.
    """
    from_curr = from_currency.strip().upper()
    to_curr = to_currency.strip().upper()

    api_key = os.environ.get("EXCHANGE_RATE_API_KEY")
    if api_key:
        url = f"https://v6.exchangerate-api.com/v6/{api_key}/latest/{from_curr}"
    else:
        url = f"https://open.er-api.com/v6/latest/{from_curr}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "SmartTravelConcierge/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        if data.get("result") != "success":
            return f"Failed to fetch exchange rates for base currency '{from_curr}'."

        rates = data.get("rates", {})
        if to_curr not in rates:
            return f"Currency code '{to_curr}' was not found in exchange rates database."

        rate = rates[to_curr]
        converted_amount = round(amount * rate, 2)

        return (
            f"Currency Conversion Result:\n"
            f"• Original Amount: {amount:,.2f} {from_curr}\n"
            f"• Converted Amount: {converted_amount:,.2f} {to_curr}\n"
            f"• Exchange Rate: 1 {from_curr} = {rate:,.4f} {to_curr}"
        )
    except Exception as e:
        return f"Error performing currency conversion: {e}"


def get_current_time(query: str) -> str:
    """Simulates getting current time for a city.

    Args:
        query: City name.

    Returns:
        Current time string.
    """
    if "sf" in query.lower() or "san francisco" in query.lower():
        tz_identifier = "America/Los_Angeles"
    elif "tokyo" in query.lower():
        tz_identifier = "Asia/Tokyo"
    elif "paris" in query.lower():
        tz_identifier = "Europe/Paris"
    else:
        tz_identifier = "UTC"

    tz = ZoneInfo(tz_identifier)
    now = datetime.datetime.now(tz)
    return f"The current time in {query} is {now.strftime('%Y-%m-%d %H:%M:%S %Z')}"


root_agent = Agent(
    name="simple_agent",
    model=Gemini(
        model=MODEL,
        retry_options=types.HttpRetryOptions(attempts=3),
    ),
    code_executor=code_executor,
    instruction=instruction,
    tools=[
        PreloadMemoryTool(),
        search_destinations,
        get_destination_details,
        add_destination,
        generate_destination_image,
        generate_destination_video,
        geocode_address,
        find_nearby_places,
        fetch_live_weather,
        convert_currency,
        get_current_time,
    ],
    after_agent_callback=generate_memories_callback,
    after_model_callback=a2ui_callback,
)

app = App(
    root_agent=root_agent,
    name="app",
)
