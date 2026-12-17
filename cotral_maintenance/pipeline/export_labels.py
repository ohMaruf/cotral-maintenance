SHEET_RANKING = "Ranking"
SHEET_TECHNICAL = "Technical details"

RANKING_HEADERS = {
    "rank": "Rank (1 = worst)",
    "stop_id": "Stop ID",
    "name": "Stop name",
    "condition": "Overall condition (0-20)",
    "level": "Condition level",
    "shelter": "Shelter (0-4)",
    "seating": "Seating (0-4)",
    "waiting_area": "Waiting area (0-4)",
    "accessibility": "Accessibility (0-4)",
    "missing": "Missing at the stop",
    "needs_review": "Needs review",
    "review_reason": "Why it needs review",
    "lat": "Latitude",
    "lon": "Longitude",
    "position": "Position",
    "found_from_gtfs_m": "Distance between found position and GTFS position (m)",
    "maps": "Google Maps",
    "street_view": "Google Street View",
}

TECHNICAL_HEADERS = {
    "stop_id": "Stop ID",
    "name": "Stop name",
    "status": "Exploration result",
    "evidence": "Evidence",
    "plate_text": "Plate text",
    "position_basis": "Position method",
    "scan_date": "Street View date",
    "start_source": "Start position source",
    "start_lat": "Start latitude",
    "start_lon": "Start longitude",
    "gtfs_lat": "GTFS latitude",
    "gtfs_lon": "GTFS longitude",
    "camera_lat": "Photo camera latitude",
    "camera_lon": "Photo camera longitude",
    "camera_heading": "Photo camera heading (degrees)",
    "stop_photos": "Stop photo files",
    "explore_reason": "Exploration note",
    "explorer_model": "Explorer model",
    "scorer_model": "Scorer model",
    "ingest_version": "Ingest version",
    "explore_version": "Explore version",
    "score_version": "Score version",
}

TOP_SCORE = 20
TOP_GRADE = 4
LEVELS = ((5, "Very poor"), (9, "Poor"), (13, "Fair"), (17, "Good"), (21, "Very good"))
GRADE_NAMES = ("Very poor", "Poor", "Fair", "Good", "Very good")
ELEMENT_NAMES = {"shelter": "Shelter", "seating": "Seating", "waiting_area": "Waiting area",
                 "accessibility": "Accessibility"}
MISSING_ELEMENT = "Missing"
MISSING_NAMES = {"shelter": "Shelter", "seating": "Seating", "lamp": "Street lamp"}
YES = "Yes"
NO = "No"
POSITION_FOUND = "Found at the stop"
POSITION_ESTIMATED = "Estimated from GTFS (may be up to 500 m off)"
LINK_MAPS = "Open in Google Maps"
LINK_STREET_VIEW = "Open in Street View"
