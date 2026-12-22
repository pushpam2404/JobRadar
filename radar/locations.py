import re
from dataclasses import dataclass
from typing import Literal

IndiaStatus = Literal["yes", "no", "unclear"]

NCR = ["Delhi", "Noida", "Gurugram"]
CITY_ALIASES = {
    "Bengaluru": ["bengaluru", "bangalore"],
    "Gurugram": ["gurugram", "gurgaon"],
    "Visakhapatnam": ["visakhapatnam", "vishakhapatnam", "vizag"],
    "Delhi": ["delhi"],
    "Noida": ["noida"],
    "Mumbai": ["mumbai", "bombay"],
    "Chennai": ["chennai", "madras"],
    "Kolkata": ["kolkata", "calcutta"],
    "Thiruvananthapuram": ["thiruvananthapuram", "trivandrum"],
    "Kochi": ["kochi", "cochin", "ernakulam"],
    "Vijayawada": ["vijayawada", "vijaywada"],
    "Vadodara": ["vadodara", "baroda"],
    "Mysuru": ["mysuru", "mysore"],
    "Mangaluru": ["mangaluru", "mangalore"],
    "Hubballi": ["hubballi", "hubli"],
} | {
    name: [name.lower()]
    for name in """Hyderabad Pune Ahmedabad Jaipur Indore Bhopal Nagpur Nashik Surat Rajkot Lucknow
    Kanpur Varanasi Agra Meerut Ghaziabad Faridabad Chandigarh Mohali Panchkula Ludhiana Amritsar
    Jalandhar Dehradun Patna Ranchi Raipur Bhubaneswar Cuttack Guwahati Siliguri Jodhpur Udaipur Kota
    Coimbatore Madurai Tiruchirappalli Salem Tirupati Guntur Nellore Rajahmundry Kakinada Warangal
    Kozhikode Thrissur Goa Jammu Srinagar Aurangabad Kolhapur Thane Hosur""".split()
}
# Also the names of places abroad, so these need "India" next to them.
AMBIGUOUS_CITIES = {"Salem"}

INDIAN_STATES = """andhra pradesh|telangana|karnataka|tamil nadu|kerala|maharashtra|gujarat|rajasthan|
uttar pradesh|madhya pradesh|west bengal|bihar|jharkhand|odisha|assam|haryana|punjab|uttarakhand|
himachal pradesh|chhattisgarh"""
ABROAD = """usa|u\\.s\\.a?|united states|america|americas|north america|south america|latam|canada|mexico|costa rica|brazil|
argentina|colombia|chile|peru|uk|united kingdom|england|scotland|ireland|emea|europe|eu|european union|germany|
france|spain|portugal|italy|netherlands|belgium|poland|romania|hungary|austria|switzerland|sweden|norway|
denmark|finland|greece|serbia|croatia|bulgaria|ukraine|turkey|türkiye|israel|uae|united arab emirates|dubai|
saudi arabia|qatar|bahrain|kuwait|oman|egypt|morocco|kenya|nigeria|south africa|pakistan|bangladesh|sri lanka|nepal|
china|hong kong|taiwan|japan|korea|south korea|singapore|malaysia|indonesia|philippines|thailand|vietnam|
australia|new zealand|california|texas|new york|washington|colorado|florida|massachusetts|illinois|arizona|
minnesota|georgia|north carolina|virginia|london|toronto|san francisco|boston|chicago|seattle|austin"""


def _words(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{re.sub(r'\n\s*', '', pattern)})\b", re.IGNORECASE)


_CITY_PATTERNS = {city: _words("|".join(names)) for city, names in CITY_ALIASES.items()}
_NCR = _words("ncr")
_INDIA = _words("india")
_STATE = _words(INDIAN_STATES)
_ABROAD = _words(ABROAD)
# Codes only count in capitals ("us" is also a word): "US", "(DE)" and "PHL - Remote".
_ABROAD_CODE = re.compile(r"\bUS\b|\((?!IN\))[A-Z]{2}\)|^\s*(?!IND)[A-Z]{3} - ")
_INDIA_CODE = re.compile(r"\(IN\)")
_REMOTE = _words("remote|virtual|work from home|wfh|anywhere|worldwide")
_WORLDWIDE = _words("worldwide|global|globally|anywhere")


@dataclass(frozen=True)
class Location:
    cities: list[str]
    india_status: IndiaStatus


def join_places(places: list[str]) -> str:
    return "; ".join(dict.fromkeys(place.strip() for place in places if place.strip()))


def says_remote(text: str) -> bool:
    return bool(_REMOTE.search(text))


def find_cities(text: str) -> list[str]:
    cities = {city for city, pattern in _CITY_PATTERNS.items() if pattern.search(text)}
    if _NCR.search(text):
        cities.update(NCR)
    if not _INDIA.search(text):
        cities -= AMBIGUOUS_CITIES
    return sorted(cities)


def locate(location_raw: str, is_remote: bool) -> Location:
    """Decide which Indian cities a listing names and whether someone in India can take it."""
    places = re.split(r"[;|]", location_raw)
    statuses = [_place_status(place, is_remote) for place in places]
    india_places = [p for p, status in zip(places, statuses) if status == "yes"]
    if india_places:
        return Location(find_cities("; ".join(india_places)), "yes")
    return Location([], "unclear" if "unclear" in statuses else "no")


def _place_status(place: str, is_remote: bool) -> IndiaStatus:
    if _INDIA.search(place):
        return "yes"
    if _ABROAD.search(place) or _ABROAD_CODE.search(place):
        return "no"
    if _INDIA_CODE.search(place) or _STATE.search(place) or find_cities(place):
        return "yes"
    if not place.strip():
        return "unclear"
    if not is_remote:
        return "no"
    return "yes" if _WORLDWIDE.search(place) else "unclear"
