"""Canonical city/location and timezone mapping mirroring frontend/src/data/cities.js."""
from typing import Dict, List, Optional

LOCATIONS: List[Dict[str, str]] = [
    {"city": "Ahmedabad", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Bengaluru", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Chennai", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Delhi", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Hyderabad", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Jaipur", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Kochi", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Kolkata", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Mumbai", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Pune", "country": "India", "timezone": "Asia/Kolkata"},
    {"city": "Austin", "country": "USA", "timezone": "America/Chicago"},
    {"city": "Boston", "country": "USA", "timezone": "America/New_York"},
    {"city": "Chicago", "country": "USA", "timezone": "America/Chicago"},
    {"city": "Dallas", "country": "USA", "timezone": "America/Chicago"},
    {"city": "Denver", "country": "USA", "timezone": "America/Denver"},
    {"city": "Honolulu", "country": "USA", "timezone": "Pacific/Honolulu"},
    {"city": "Los Angeles", "country": "USA", "timezone": "America/Los_Angeles"},
    {"city": "New York", "country": "USA", "timezone": "America/New_York"},
    {"city": "San Francisco", "country": "USA", "timezone": "America/Los_Angeles"},
    {"city": "Seattle", "country": "USA", "timezone": "America/Los_Angeles"},
]


def location_label(city: str, country: str) -> str:
    return f"{city}, {country}"


_LABEL_TO_TIMEZONE: Dict[str, str] = {
    location_label(item["city"], item["country"]): item["timezone"]
    for item in LOCATIONS
}


def get_timezone(label: Optional[str]) -> Optional[str]:
    if not label:
        return None
    return _LABEL_TO_TIMEZONE.get(str(label).strip())


def all_location_labels() -> List[str]:
    return [location_label(item["city"], item["country"]) for item in LOCATIONS]
