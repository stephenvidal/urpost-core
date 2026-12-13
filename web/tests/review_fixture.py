"""A minimal read-only running order for the browser tests that fake the API."""
def review_view(item):
    rev = item["revisions"][-1]
    mid = rev["media_id"] or item["media_id"]
    return {"possible": True, "content_id": item["id"], "rev": rev["rev"], "approved": rev["approved"],
            "review_key": f"review-{item['id']}-{rev['rev']}", "timing_review": False, "placement": item.get("airs") or {"state": "none"},
            "airing_rev": item.get("latest_approved_rev"), "changes": [], "recording": item["title"],
            "duration": 120, "start": 0, "end": 120, "total": 120, "video_id": mid, "notes": [], "hidden": [],
            "parts": [{"role": "main", "seconds": 120, "media_id": mid, "inpoint": 0, "image": False, "ready": True}],
            "cinematic": "cinematic" in rev["data"], "slots": {"intro": None, "closing": None}}
