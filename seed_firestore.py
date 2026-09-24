import sys
import google.auth
from google.cloud import firestore

PROJECT_ID = "qwiklabs-gcp-01-6a3970b3bb60"

SAMPLE_DESTINATIONS = [
    {
        "id": "tokyo",
        "name": "Tokyo",
        "country": "Japan",
        "category": "Culture & City",
        "description": "A bustling metropolis blending ultra-modern skyscrapers with historic temples and world-class culinary scenes.",
        "avg_daily_cost_usd": 150,
        "best_season": "Spring (Cherry Blossoms) & Autumn",
        "popular_activities": ["Shinjuku Nightlife", "Senso-ji Temple", "Tsukiji Outer Market Food Tour"],
        "rating": 4.9,
    },
    {
        "id": "kyoto",
        "name": "Kyoto",
        "country": "Japan",
        "category": "Historical & Culture",
        "description": "Japan's ancient capital, famous for classical Buddhist temples, gardens, imperial palaces, and traditional wooden houses.",
        "avg_daily_cost_usd": 130,
        "best_season": "Autumn Foliage & Spring",
        "popular_activities": ["Fushimi Inari Shrine Hike", "Arashiyama Bamboo Grove", "Kinkaku-ji Golden Pavilion"],
        "rating": 4.8,
    },
    {
        "id": "paris",
        "name": "Paris",
        "country": "France",
        "category": "Art & Romance",
        "description": "The City of Light, renowned for haute cuisine, iconic architecture, historic museums, and romantic atmosphere.",
        "avg_daily_cost_usd": 200,
        "best_season": "Spring & Early Autumn",
        "popular_activities": ["Eiffel Tower Sunset", "Louvre Museum Tour", "Montmartre Walking Trail"],
        "rating": 4.7,
    },
    {
        "id": "bali",
        "name": "Bali",
        "country": "Indonesia",
        "category": "Tropical & Wellness",
        "description": "An Indonesian island known for its forested volcanic mountains, iconic rice paddies, beaches, and coral reefs.",
        "avg_daily_cost_usd": 75,
        "best_season": "Dry Season (April to October)",
        "popular_activities": ["Ubud Monkey Forest", "Tegallalang Rice Terraces", "Canggu Sunset Surfing"],
        "rating": 4.6,
    },
    {
        "id": "new-york",
        "name": "New York City",
        "country": "USA",
        "category": "Metropolitan & Entertainment",
        "description": "The global hub of art, culture, fashion, and theater, featuring iconic skyline views and vibrant neighborhoods.",
        "avg_daily_cost_usd": 250,
        "best_season": "Autumn & Spring",
        "popular_activities": ["Central Park Stroll", "Broadway Show", "The Met Museum Visit"],
        "rating": 4.8,
    },
]


def seed_database():
    print(f"Connecting to Firestore for project: {PROJECT_ID}...")
    creds, _ = google.auth.default(
        scopes=[
            "https://www.googleapis.com/auth/cloud-platform",
            "https://www.googleapis.com/auth/datastore",
        ]
    )
    db = firestore.Client(project=PROJECT_ID, credentials=creds)
    collection_ref = db.collection("destinations")

    count = 0
    for dest in SAMPLE_DESTINATIONS:
        doc_id = dest["id"]
        doc_ref = collection_ref.document(doc_id)
        doc_ref.set(dest)
        print(f"  ✓ Seeded destination: {dest['name']} (ID: {doc_id})")
        count += 1

    print(f"Successfully seeded {count} destinations into Firestore collection 'destinations'.")


if __name__ == "__main__":
    try:
        seed_database()
    except Exception as e:
        print(f"Error seeding Firestore: {e}", file=sys.stderr)
        sys.exit(1)
