import json
import os
import azure
import redis
import msal
from datetime import datetime, timezone
import aws
from sqlalchemy.exc import SQLAlchemyError  # or OperationalError for connection-only
import tempfile
import writedb
import replay
from flask import Flask, jsonify, render_template, request, redirect, send_from_directory, session, url_for, Response
app = Flask(__name__, template_folder='Templates')
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-in-production")
CLIENT_ID = os.environ.get("MSAL_CLIENT_ID")
CLIENT_SECRET = os.environ.get("MSAL_CLIENT_SECRET")
REDIRECT_URI = os.environ.get("MSAL_REDIRECT_URI", "http://localhost:5000/")
TENANT_ID = os.environ.get("MSAL_TENANT_ID")
AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}" if TENANT_ID else ""
SCOPE = ["User.Read"]
ENDPOINT = "https://graph.microsoft.com/User.Read"
AUTH_ENABLED = True

IDEMPOTENCY_TTL = 86400  # 24h

def _redis():
    return redis.Redis(
        host=os.environ.get("REDIS_HOST", "localhost"),
        port=int(os.environ.get("REDIS_PORT", "6379")),
        decode_responses=True,
        username=os.environ.get("REDIS_USERNAME") or None,
        password=os.environ.get("REDIS_PASSWORD") or None,
    )

def get_idempotent_response(key):
    if not key:
        return None, False
    r = _redis().get(f"idempotency:{key}")
    if r is None:
        return None, False
    return r, True

def set_idempotent_response(key, body, status=200, ttl=IDEMPOTENCY_TTL):
    if not key:
        return
    stored = json.dumps({"status": status, "body": body})
    _redis().setex(f"idempotency:{key}", ttl, stored)

def _idempotent_cached(key):
    cached, ok = get_idempotent_response(key)
    if not ok or not cached:
        return None
    obj = json.loads(cached)
    return Response(obj["body"], status=obj["status"], mimetype="application/json")

def _idempotent_save(key, resp):
    if key and resp.status_code in (200, 201):
        set_idempotent_response(key, resp.get_data(as_text=True), resp.status_code)
    return resp
@app.errorhandler(SQLAlchemyError)
def handle_db_error(err):
    return jsonify({"error": "Database temporarily unavailable. Please try again later."}), 503
def _msal_app():
    return msal.ConfidentialClientApplication(CLIENT_ID, authority=AUTHORITY, client_credential=CLIENT_SECRET)
def _logged_in():
    return bool(session.get("user"))
@app.route("/")
def login_page():
    """Show the login page (with 'Login with Microsoft' button)."""
    # If Microsoft redirected here with ?code=..., send to callback so token is exchanged
    if request.args.get("code"):
        return redirect(url_for("auth_callback", code=request.args.get("code")))
    if AUTH_ENABLED and _logged_in():
        return redirect(url_for("home"))
    return render_template("login.html")
@app.route("/auth/microsoft")
def auth_microsoft():
    """Redirect to Microsoft sign-in."""
    msal_app = _msal_app()
    auth_url = msal_app.get_authorization_request_url(SCOPE, redirect_uri=REDIRECT_URI)
    return redirect(auth_url)
@app.route("/auth/callback")
def auth_callback():
    """Handle redirect from Microsoft with ?code=... (use this as redirect_uri if you can)."""
    code = request.args.get("code")
    if not code:
        return redirect(url_for("login_page"))
    msal_app = _msal_app()
    result = msal_app.acquire_token_by_authorization_code(code, scopes=SCOPE, redirect_uri=REDIRECT_URI)
    if "error" in result:
        return redirect(url_for("login_page"))
    user = result.get("id_token_claims") or {}
    session["user"] = {"name": user.get("name"), "preferred_username": user.get("preferred_username"), "oid": user.get("oid")}
    return redirect(url_for("home"))

@app.route("/stepAction", methods=["POST"])
def stepAction():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    req = request.get_json(force=True, silent=True) or {}
    stepEvent = req.get('stepEvent')
    stepDescription = req.get('stepDescription') or ""
    stepNumber = req.get('stepNumber')
    projectId = req.get('projectId')
    try:
        writedb.insert_step(projectId, stepEvent, stepNumber,stepDescription)
    except SQLAlchemyError as e:
        return handle_db_error(e)
    return _idempotent_save(key, jsonify({"message": "Step created successfully"}))
@app.route("/componentAction", methods=["POST"])
def componentAction():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    req = request.get_json(force=True, silent=True) or {}
    componentEvent = req.get('componentEvent')
    componentDescription = req.get('componentDescription')
    componentName = req.get('componentName')
    projectId = req.get('projectId')
    try:
        writedb.insert_component(projectId, componentEvent, componentName, componentDescription)
    except SQLAlchemyError as e:
        return handle_db_error(e)
    return _idempotent_save(key, jsonify({"message": "Component created successfully"}))
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))

@app.route("/projectMaker")
def projectMaker():
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("makeProject.html")
@app.route("/createProject", methods=["POST"])
def createProject():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    req = request.get_json(force=True, silent=True) or {}
    title = req.get('title')
    summary = req.get('summary')
    steps = req.get('steps')
    components = req.get('components')
    try:
        writedb.make_project(session["user"]["oid"], title, summary, steps, components)
    except SQLAlchemyError as e:
        return handle_db_error(e)
    return _idempotent_save(key, jsonify({"message": "Project created successfully"}))
@app.route("/allprojects")
def allprojects():
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("allprojects.html")
@app.route("/getproject", methods=["POST"])
def getproject():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    req = request.get_json(force=True, silent=True) or {}
    projectId = req.get('projectId')
    try:
        result = replay.run_replay_demo(projectId,session["user"]["oid"])
    except SQLAlchemyError as e:
        return handle_db_error(e)
    return _idempotent_save(key, jsonify(result))
@app.route("/getprojects", methods=["GET"])
def getprojects():
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    try:
        result = replay.get_project(session["user"]["oid"])
    except SQLAlchemyError as e:
        return handle_db_error(e)
    return jsonify(result)
@app.route("/project")
def project():
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("project.html")
@app.route("/home")
def home():
    # OAuth callback: Microsoft redirects to REDIRECT_URI (e.g. /) with ?code=...
    code = request.args.get("code")
    if code:
        msal_app = _msal_app()
        result = msal_app.acquire_token_by_authorization_code(code, scopes=SCOPE, redirect_uri=REDIRECT_URI)
        if "error" not in result:
            user = result.get("id_token_claims") or {}
            session["user"] = {"name": user.get("name"), "preferred_username": user.get("preferred_username"), "oid": user.get("oid")}
            print(session["user"]["oid"])
        return redirect(url_for("home"))
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("home.html")
@app.route("/dynamic")
def dynamic_page():
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("dynamic.html")
@app.route("/instructions")
def instructions_page():
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("Instructions.html")
@app.route('/project.pdf')
def project_pdf():
    return send_from_directory('Templates', 'project.pdf', as_attachment=True)
@app.route("/getRoadmap", methods=["POST"])
def get_roadmap():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    data = request.get_json()
    dt = datetime.now(timezone.utc)
    data["timestamp"] = dt.isoformat(timespec="seconds")
    data["event_type"] = "roadmaps_picked"
    aws.roadmapPicked.log_event(data)
    snapshot = replay.db.reference("/"+data["topic"]).get()
    info = json.dumps(snapshot, indent=2, ensure_ascii=False)
    return _idempotent_save(key, jsonify({'info': info}))
@app.route("/makeProject", methods=["POST"])
def makeProject():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    req = request.get_json(force=True, silent=True) or {}
    dt = datetime.now(timezone.utc)
    req["timestamp"] = dt.isoformat(timespec="seconds")
    req["event_type"] = "project_generated"
    prompt = req.get("prompt", "")
    aws.projectGenerated.log_event(req)
    result = azure.generateProject(prompt)
    return _idempotent_save(key, jsonify(result))
@app.route('/review', methods=['POST'])
def review():
    key = request.headers.get("Idempotency-Key")
    cached = _idempotent_cached(key)
    if cached is not None:
        return cached
    f = request.files.get('zipfile')
    steps = request.form.get('steps')
    number = int(request.form.get('number'))
    projectId = request.form.get('projectId')
    if not f or f.filename == '':
        return jsonify({"error": "no file"}), 400
    path = os.path.join(tempfile.gettempdir(), f.filename or 'upload.zip')
    f.save(path)
    scan_result = azure.scan_project(path)
    if scan_result.get("errors"):
        if os.path.isfile(path):
            os.remove(path)
        return jsonify({
            "error": "Submission has component markup errors. Fix them and re-upload.",
            "details": scan_result["errors"],
            "warnings": scan_result.get("warnings", []),
        }), 400
    newProject = scan_result["components"]
    try:
        fullreplay = replay.run_replay_demo(projectId,session["user"]["oid"])
    except SQLAlchemyError as e:
        return handle_db_error(e)
    incompleteProject = fullreplay["components"]
    all_steps = fullreplay["steps"]
    if not azure.completeSteps(incompleteProject, newProject, steps, number):
        return jsonify({"message": "Project not completed"})
    writedb.catch_up(projectId, number, all_steps)
    my_list = azure.get_difference(incompleteProject, newProject, fullreplay["summary"])
    
    for item in my_list:
        try:
            writedb.insert_component(projectId, "update_description", item["name"], item["description"])
        except SQLAlchemyError as e:
            return handle_db_error(e)
        try:
            writedb.insert_component(projectId, "update_code", item["name"], item["newCode"])
        except SQLAlchemyError as e:
            return handle_db_error(e)
    if os.path.isfile(path):
        os.remove(path)
    return _idempotent_save(key, jsonify({"message": "Project has been updated!"}))

@app.route("/getProductivity", methods=["GET"])
def getProductivity():
    if AUTH_ENABLED and not _logged_in():
        return jsonify({"error": "Unauthorized"}), 401
    project_id = request.args.get("projectId")
    window = request.args.get("window")
    window_days = None
    if window is not None and project_id is None:
        try:
            w = int(window)
            if w in (7, 30, 60):
                window_days = w
        except (ValueError, TypeError):
            pass
    try:
        if project_id is not None:
            project_id = int(project_id)
            projects = replay.get_project(session["user"]["oid"])
            if not any(p["projectId"] == project_id for p in projects):
                return jsonify({"error": "Project not found"}), 404
            result = replay.get_productivity_for_project(project_id)
        else:
            result = replay.get_productivity(session["user"]["oid"], window_days=window_days)
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid projectId"}), 400
    except SQLAlchemyError as e:
        return handle_db_error(e)
    return jsonify(result)
@app.route("/productivity")
def productivity():
    if AUTH_ENABLED and not _logged_in():
        return redirect(url_for("login_page"))
    return render_template("productivity.html")
if __name__ == '__main__':
    app.run(debug=True)