import math
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import settings
from app.schemas import only_digits


@dataclass
class ValidatedAddress:
    place_id: str | None
    formatted_address: str
    lat: float
    lng: float
    precision: str
    rua: str | None = None
    numero: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    uf: str | None = None
    cep: str | None = None


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate great-circle distance in meters between two WGS84 points."""
    radius_m = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius_m * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _extract_component(components: list[dict[str, Any]], *types: str, short: bool = False) -> str | None:
    for target_type in types:
        for comp in components:
            if target_type in comp.get("types", []):
                val = comp.get("short_name" if short else "long_name")
                if val:
                    return str(val).strip()
    return None


def _parse_geocode_result(result: dict[str, Any]) -> ValidatedAddress | None:
    geometry = result.get("geometry", {})
    location = geometry.get("location", {})
    lat = location.get("lat")
    lng = location.get("lng")
    if lat is None or lng is None:
        return None

    components = result.get("address_components", [])
    cep_raw = _extract_component(components, "postal_code")
    cep_digits = only_digits(cep_raw)[:8] if cep_raw else None
    if cep_digits and len(cep_digits) != 8:
        cep_digits = None

    return ValidatedAddress(
        place_id=result.get("place_id"),
        formatted_address=result.get("formatted_address", ""),
        lat=float(lat),
        lng=float(lng),
        precision=str(geometry.get("location_type", "APPROXIMATE")),
        rua=_extract_component(components, "route"),
        numero=_extract_component(components, "street_number"),
        bairro=_extract_component(
            components, "sublocality_level_1", "sublocality", "neighborhood"
        ),
        cidade=_extract_component(components, "administrative_area_level_2", "locality"),
        uf=_extract_component(components, "administrative_area_level_1", short=True),
        cep=cep_digits,
    )


def _try_address_validation_api(
    address_line: str,
    cep: str | None,
    bairro: str | None,
    cidade: str | None,
) -> ValidatedAddress | None:
    if not settings.google_api_key:
        return None

    lines = [address_line]
    if bairro:
        lines.append(bairro)

    payload: dict[str, Any] = {
        "address": {
            "regionCode": "BR",
            "addressLines": lines,
        }
    }
    if cep:
        payload["address"]["postalCode"] = cep
    if cidade:
        payload["address"]["locality"] = cidade

    try:
        with httpx.Client(timeout=6.0) as client:
            res = client.post(
                "https://addressvalidation.googleapis.com/v1:validateAddress",
                params={"key": settings.google_api_key},
                json=payload,
            )
            if res.status_code != 200:
                return None
            data = res.json().get("result", {})
    except httpx.HTTPError:
        return None

    geocode = data.get("geocode", {})
    loc = geocode.get("location", {})
    lat = loc.get("latitude")
    lng = loc.get("longitude")
    if lat is None or lng is None:
        return None

    address_obj = data.get("address", {})
    postal = address_obj.get("postalAddress", {})
    comp_map: dict[str, str] = {}
    for comp in address_obj.get("addressComponents", []):
        ctype = comp.get("componentType")
        text = comp.get("componentName", {}).get("text")
        if ctype and text:
            comp_map[ctype] = str(text).strip()

    cep_digits = only_digits(comp_map.get("postal_code") or postal.get("postalCode", ""))[:8]
    return ValidatedAddress(
        place_id=geocode.get("placeId"),
        formatted_address=address_obj.get("formattedAddress", address_line),
        lat=float(lat),
        lng=float(lng),
        precision=str(data.get("verdict", {}).get("validationGranularity", "OTHER")),
        rua=comp_map.get("route"),
        numero=comp_map.get("street_number"),
        bairro=comp_map.get("sublocality_level_1") or bairro,
        cidade=postal.get("locality") or cidade,
        uf=postal.get("administrativeArea"),
        cep=cep_digits if len(cep_digits) == 8 else None,
    )


def validate_and_geocode_address(
    rua: str | None,
    numero: str | None,
    bairro: str | None,
    cep: str | None = None,
    cidade: str | None = None,
) -> ValidatedAddress | None:
    """Validate and geocode a Brazilian address using Google Maps Geocoding + Address Validation."""
    if not settings.google_api_key:
        return None

    street_part = ", ".join(p for p in [rua, numero] if p)
    parts = [p for p in [street_part, bairro, cidade, "Brasil"] if p]
    if not parts:
        return None

    query = " - ".join(parts)
    params: dict[str, str] = {
        "address": query,
        "language": "pt-BR",
        "region": "br",
        "key": settings.google_api_key,
    }
    cep_digits = only_digits(cep or "")
    if len(cep_digits) == 8:
        params["components"] = f"country:BR|postal_code:{cep_digits}"
    else:
        params["components"] = "country:BR"

    try:
        with httpx.Client(timeout=6.0) as client:
            res = client.get("https://maps.googleapis.com/maps/api/geocode/json", params=params)
            if res.status_code == 200:
                body = res.json()
                if body.get("status") == "OK" and body.get("results"):
                    parsed = _parse_geocode_result(body["results"][0])
                    if parsed is not None:
                        return parsed
    except httpx.HTTPError:
        return None

    return _try_address_validation_api(street_part or query, cep_digits or None, bairro, cidade)
