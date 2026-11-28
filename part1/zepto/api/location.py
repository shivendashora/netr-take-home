"""Setting the delivery location: which Zepto store serves each address."""
import json

from ..config import COORDS, GET_PAGE


def resolve_store(client, locality, cache_dir):
    """Set the delivery location: ask Zepto which store serves this lat/lng.
    Returns the store id plus the store headers every search must carry. Cached per day."""
    cache = cache_dir / f"location_{locality}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))["resolved"]

    lat, lng = COORDS[locality]
    d = client.call("GET", GET_PAGE, params={
        "latitude": lat, "longitude": lng, "page_type": "HOME", "version": "v2",
        "show_new_eta_banner": "true", "page_size": 3, "enforce_platform_type": "DESKTOP"})

    # Make sure Zepto actually delivers here
    ssr = d.get("storeServiceableResponse") or {}
    if not ssr.get("serviceable") or not ssr.get("storeId"):
        raise RuntimeError(f"{locality} not serviceable: {json.dumps(ssr)[:300]}")

    # Build the store headers the app sends with searches (main + backup store, delivery times)
    info = (d.get("storeServiceableInfo") or {}).get("storeServiceability") or {}
    etas = {k: v.get("eta") for k, v in (info.get("data") or {}).items()
            if v.get("type") in ("PRIMARY_STORE", "SECONDARY_STORE")}
    ids = [ssr["storeId"], *ssr.get("secondaryStoreIds", [])]
    resolved = {"lat": lat, "lng": lng, "store_id": ssr["storeId"],
                "store_name": (d.get("storeDetailsResponse") or {}).get("name"),
                "headers": {"store_id": ssr["storeId"], "storeid": ssr["storeId"], "store_ids": ",".join(ids),
                            "store_etas": json.dumps(etas, separators=(",", ":")),
                            "store_serviceability": json.dumps(info, separators=(",", ":"))}}

    # Save it, so we know which store each locality used
    cache.write_text(json.dumps({"resolved": resolved, "storeServiceableResponse": ssr,
                                 "storeDetailsResponse": d.get("storeDetailsResponse")}, indent=1),
                     encoding="utf-8")
    return resolved
