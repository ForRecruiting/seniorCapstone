from sqlalchemy import create_engine, text
import os
import firebase_admin
from datetime import datetime, timedelta, date
from firebase_admin import credentials
from firebase_admin import db

_here = os.path.dirname(os.path.abspath(__file__))
_default_firebase_cred = os.path.join(_here, "Templates", "edtech-9ab6f-firebase-adminsdk-fbsvc-001d48abe2.json")
_firebase_cred_path = os.environ.get("FIREBASE_CREDENTIALS_PATH", _default_firebase_cred)
if not os.path.isfile(_firebase_cred_path):
    _firebase_cred_path = _default_firebase_cred
cred = credentials.Certificate(_firebase_cred_path)
firebase_admin.initialize_app(cred, {
    'databaseURL': 'https://edtech-9ab6f-default-rtdb.firebaseio.com'
})
ref = db.reference()    
# Build connection string
DATABASE_URL = os.environ.get("DATABASE_URL")

# Create engine with longer connect timeout (default is ~10s, 60s may help on slow networks)
engine = create_engine(DATABASE_URL, echo=True)

# Test connection + simple query
def get_step_events(project_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT * FROM StepEvent WHERE ProjectId = :project_id"),
            {"project_id": project_id},
        )
        rows = result.fetchall()
        return [dict(row._mapping) for row in rows]

def get_component_events(project_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT * FROM ComponentEvent WHERE ProjectId = :project_id"),
            {"project_id": project_id},
        )
        rows = result.fetchall()
        return [dict(row._mapping) for row in rows]

def get_project(user_id):
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT * FROM Projects WHERE UserId = :user_id"),
            {"user_id": user_id},
        )
        rows = result.fetchall()
        return [dict(row._mapping) for row in rows]

class step:
    def __init__(self, description):
        self.description = description
        self.state = "not_started"
        self.start_time = ""
        self.end_time = ""
    def start(self,start_time):
        self.state = "in_progress"
        self.start_time = start_time
    def end(self,end_time):
        self.state = "completed"
        self.end_time = end_time
class project:
    def __init__(self, title, summary):
        self.title = title
        self.summary = summary
        self.components = []
        self.steps = []
    def create_step(self, description, index):
        if index < 0 or index > len(self.steps):
            raise ValueError("Invalid index")
        new_step = step(description)
        self.steps.insert(index, new_step)
        print(f"Step {index} created: {new_step.description}")
        return new_step
    def read_steps(self):
        json_format = []
        for s in self.steps:
            json_format.append({
                "description": s.description,
                "state": s.state,
                "start_time": s.start_time,
                "end_time": s.end_time,
            })
        return json_format
    def update_step(self, index, description):
        if index < 0 or index >= len(self.steps):
            raise ValueError("Invalid index")
        self.steps[index].description = description
    def delete_step(self, index):
        if index < 0 or index >= len(self.steps):
            raise ValueError("Invalid index")
        self.steps.pop(index)
    def start_step(self, index,start_time):
        if index < 0 or index >= len(self.steps):
            raise ValueError("Invalid index")
        self.steps[index].start(start_time)
    def complete_step(self, step_id,end_time):
        if step_id < 0 or step_id >= len(self.steps):
            raise ValueError("Invalid index")
        self.steps[step_id].end(end_time)
        if step_id + 1 < len(self.steps):
            self.steps[step_id + 1].start(end_time)
    def create_component(self, name):
        if any(component["name"] == name for component in self.components):
            raise ValueError("Component already exists")
        self.components.append({"name": name, "description": "Not started", "CodeSnippet": "Not started"})
    def read_components(self):
        return self.components
    def get_status(self):
        in_progress = False
        completed = False
        for step in self.steps:
            if step.state == "in_progress":
                in_progress = True
            if step.state == "completed":
                completed = True
        if in_progress:
            return "In Progress"
        if completed:
            return "Completed"
        return "Not started"
    def update_description(self, name, description):
        if not any(component["name"] == name for component in self.components):
            raise ValueError("Component not found",name)
        self.components[self.components.index(next(component for component in self.components if component["name"] == name))]["description"] = description
    def update_code(self, name, code):
        if not any(component["name"] == name for component in self.components):
            raise ValueError("Component not found")
        self.components[self.components.index(next(component for component in self.components if component["name"] == name))]["CodeSnippet"] = code
    def update_name(self, old_name, new_name):
        if not any(component["name"] == old_name for component in self.components):
            raise ValueError("Component not found")
        self.components[self.components.index(next(component for component in self.components if component["name"] == old_name))]["name"] = new_name
    def set_component_code(self, name, code):
        if not any(component["name"] == name for component in self.components):
            raise ValueError("Component not found")
        self.components[self.components.index(next(component for component in self.components if component["name"] == name))]["CodeSnippet"] = code
    def delete_component(self, name):
        if not any(component["name"] == name for component in self.components):
            raise ValueError("Component not found")
        self.components.pop(self.components.index(next(component for component in self.components if component["name"] == name)))
    def replay_to_completion(self,allEvents):
        allEvents.sort(key=lambda x: x["EventTime"])
        for event in allEvents:
            if event["EventType"] == "create_step":
                self.create_step(event["Description"], event["Number"])
            elif event["EventType"] == "update_step":
                self.update_step(event["Number"], event["Description"])
            elif event["EventType"] == "delete_step":
                self.delete_step(event["Number"])
            elif event["EventType"] == "start_step":
                self.start_step(event["Number"],event["EventTime"])
            elif event["EventType"] == "complete_step":
                self.complete_step(event["Number"],event["EventTime"])
            elif event["EventType"] == "create_component":
                self.create_component(event["Name"])
            elif event["EventType"] == "update_description":
                self.update_description(event["Name"],event["Description"])
            elif event["EventType"] == "update_name":
                self.update_name(event["Name"],event["Description"])
            elif event["EventType"] == "update_code":
                self.update_code(event["Name"],event["Description"])
            elif event["EventType"] == "delete_component":
                self.delete_component(event["Name"])
        result = dict()

        result["status"] = self.get_status()
        result["steps"] = self.read_steps()
        result["components"] = self.read_components()
        result["allEvents"] = allEvents
        result["title"] = self.title
        result["summary"] = self.summary
        return result

# Dummy events for testing - will be replaced by SQL DB pulls
# Component events: EventType, Name, Status, EventTime
# Step events: EventType, Number, Description, EventTime


def run_replay_demo(project_id, user_id):
    try:
        pid = int(project_id)
    except (TypeError, ValueError):
        return {"error": "Project not found"}
    projects = get_project(user_id)
    if not projects:
        return {"error": "Project not found"}
    project_data = next((p for p in projects if p["projectId"] == pid), None)
    if not project_data:
        return {"error": "Project not found"}
    step_events = get_step_events(project_id)
    component_events = get_component_events(project_id)
    p = project(project_data["Title"], project_data["Summary"])
    allEvents = step_events + component_events
    return p.replay_to_completion(allEvents)

def _event_day(et):
    """Get date (day) from EventTime for grouping. Handles datetime or ISO string."""
    if hasattr(et, "date"):
        return et.date()
    if isinstance(et, str):
        return datetime.fromisoformat(et.replace("Z", "+00:00")).date()
    return et


def getAllEvents(user_id):
    from collections import defaultdict

    projects = get_project(user_id)
    all_events_flat = []
    for proj in projects:
        result = run_replay_demo(proj["projectId"], user_id)
        for event in result["allEvents"]:
            e = dict(event)
            e["projectId"] = proj["projectId"]
            e["projectTitle"] = result["title"]
            all_events_flat.append(e)

    all_events_flat.sort(key=lambda e: e["EventTime"])

    by_day = defaultdict(list)
    for event in all_events_flat:
        day = _event_day(event["EventTime"])
        by_day[day].append(event)

    if not by_day:
        return {"by_day": [], "total_events": 0}

    min_date = min(by_day.keys())
    max_date = max(by_day.keys())
    by_day_list = []
    current = min_date
    while current <= max_date:
        events_on_day = by_day.get(current, [])
        by_day_list.append({
            "date": current.isoformat(),
            "count": len(events_on_day),
            "events": events_on_day,
        })
        current += timedelta(days=1)

    return {
        "by_day": by_day_list,
        "total_events": len(all_events_flat),
    }


def get_productivity(user_id, window_days=None):
    """Productivity for all projects. If window_days is 7, 30, or 60, returns activity metrics (filtered + advanced)."""
    if window_days in (7, 30, 60):
        return get_activity_metrics(user_id, window_days)
    return getAllEvents(user_id)


def get_activity_metrics(user_id, window_days=30):
    """Filter by_day to last window_days and compute advanced metrics."""
    from collections import defaultdict

    raw = getAllEvents(user_id)
    by_day_list = raw.get("by_day") or []
    if not by_day_list:
        return _empty_activity_metrics()

    today = date.today()
    cutoff = today - timedelta(days=window_days)

    filtered_by_day = []
    for day_obj in by_day_list:
        d_str = day_obj["date"]
        try:
            d = datetime.strptime(d_str, "%Y-%m-%d").date()
        except (ValueError, TypeError):
            continue
        if cutoff <= d <= today:
            filtered_by_day.append(day_obj)

    all_events_flat = []
    for day_obj in filtered_by_day:
        all_events_flat.extend(day_obj.get("events") or [])

    total_events = sum(len(d.get("events") or []) for d in filtered_by_day)

    by_project = defaultdict(lambda: {"projectId": None, "projectTitle": "", "count": 0})
    for e in all_events_flat:
        pid = e.get("projectId") or e.get("ProjectId")
        title = e.get("projectTitle") or ""
        key = (pid, title)
        by_project[key]["projectId"] = pid
        by_project[key]["projectTitle"] = title or ("Project " + str(pid))
        by_project[key]["count"] += 1
    events_per_project = list(by_project.values())

    WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    by_weekday = defaultdict(int)
    for e in all_events_flat:
        et = e.get("EventTime")
        if et is None:
            continue
        if hasattr(et, "date"):
            d = et.date()
        elif isinstance(et, str):
            d = datetime.fromisoformat(et.replace("Z", "+00:00")).date()
        else:
            continue
        by_weekday[d.weekday()] += 1
    events_by_weekday = [{"weekday": WEEKDAYS[i], "count": by_weekday[i]} for i in range(7)]

    sorted_days = sorted(
        [d for d in filtered_by_day if (d.get("count") or 0) >= 1],
        key=lambda x: x["date"],
    )
    longest_streak = 0
    current = 0
    prev = None
    for day_obj in sorted_days:
        try:
            d = datetime.strptime(day_obj["date"], "%Y-%m-%d").date()
        except (ValueError, TypeError):
            continue
        if prev is None or (d - prev).days == 1:
            current += 1
        else:
            current = 1
        prev = d
        longest_streak = max(longest_streak, current)

    steps_events = [e for e in all_events_flat if e.get("EventType") == "complete_step"]
    by_week_steps = defaultdict(int)
    for e in steps_events:
        et = e.get("EventTime")
        if et is None:
            continue
        if hasattr(et, "date"):
            d = et.date()
        elif isinstance(et, str):
            d = datetime.fromisoformat(et.replace("Z", "+00:00")).date()
        else:
            continue
        iso = d.isocalendar()
        by_week_steps[f"{iso[0]}-W{iso[1]:02d}"] += 1
    steps_completed_per_week = [{"week": k, "count": v} for k, v in sorted(by_week_steps.items(), reverse=True)[:10]]

    comp_events = [e for e in all_events_flat if e.get("EventType") in ("update_code", "update_description")]
    by_week_comp = defaultdict(int)
    for e in comp_events:
        et = e.get("EventTime")
        if et is None:
            continue
        if hasattr(et, "date"):
            d = et.date()
        elif isinstance(et, str):
            d = datetime.fromisoformat(et.replace("Z", "+00:00")).date()
        else:
            continue
        iso = d.isocalendar()
        by_week_comp[f"{iso[0]}-W{iso[1]:02d}"] += 1
    component_updates_per_week = [{"week": k, "count": v} for k, v in sorted(by_week_comp.items(), reverse=True)[:10]]

    project_switching_days = 0
    for day_obj in filtered_by_day:
        events = day_obj.get("events") or []
        pids = set(e.get("projectId") or e.get("ProjectId") for e in events)
        pids.discard(None)
        if len(pids) > 1:
            project_switching_days += 1

    return {
        "by_day": filtered_by_day,
        "total_events": total_events,
        "events_per_project": events_per_project,
        "events_by_weekday": events_by_weekday,
        "longest_streak": longest_streak,
        "steps_completed_per_week": steps_completed_per_week,
        "component_updates_per_week": component_updates_per_week,
        "project_switching_days": project_switching_days,
    }


def _empty_activity_metrics():
    return {
        "by_day": [],
        "total_events": 0,
        "events_per_project": [],
        "events_by_weekday": [{"weekday": d, "count": 0} for d in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]],
        "longest_streak": 0,
        "steps_completed_per_week": [],
        "component_updates_per_week": [],
        "project_switching_days": 0,
    }


def get_productivity_for_project(project_id):
    """Productivity metrics for a single project: by_day (date, count, events) plus total_events."""
    from collections import defaultdict

    step_events = get_step_events(project_id)
    component_events = get_component_events(project_id)
    all_events_flat = step_events + component_events
    all_events_flat.sort(key=lambda e: e["EventTime"])

    by_day = defaultdict(list)
    for event in all_events_flat:
        day = _event_day(event["EventTime"])
        by_day[day].append(event)

    if not by_day:
        return {"by_day": [], "total_events": 0}

    min_date = min(by_day.keys())
    max_date = max(by_day.keys())
    by_day_list = []
    current = min_date
    while current <= max_date:
        events_on_day = by_day.get(current, [])
        by_day_list.append({
            "date": current.isoformat(),
            "count": len(events_on_day),
            "events": events_on_day,
        })
        current += timedelta(days=1)

    return {
        "by_day": by_day_list,
        "total_events": len(all_events_flat),
    }


# def _json_default(obj):
#     from datetime import datetime, date
#     if isinstance(obj, (datetime, date)):
#         return obj.isoformat()
#     raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

# with open(os.path.join(_here, "Templates", "hello.json"), "w") as f:
#     json.dump(getAllEvents("f69adf76-1fd4-419b-ae89-ab2dbbd74865"), f, indent=2, default=_json_default)
