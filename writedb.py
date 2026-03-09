# import firebase_admin
# import json
# import os
# from firebase_admin import credentials
# from firebase_admin import db
import os
from sqlalchemy import create_engine, text

# _here = os.path.dirname(os.path.abspath(__file__))
# cred = credentials.Certificate(os.path.join(_here, "Templates", "edtech-9ab6f-firebase-adminsdk-fbsvc-001d48abe2.json"))
# firebase_admin.initialize_app(cred, {
#     'databaseURL': 'https://edtech-9ab6f-default-rtdb.firebaseio.com'
# })
# ref = db.reference()
# print("Successfully connected to the Realtime Database instance!")
# def upload_json_to_db(data, db_path='/', push=False):
#     target_ref = db.reference(db_path)
#     if push:
#         target_ref.push(data)
#     else:
#         target_ref.set(data)
# def upload_json_file_to_db(file_path, db_path='/', push=False):
#     with open(file_path, 'r', encoding='utf-8') as f:
#         payload = json.load(f)
#     upload_json_to_db(payload, db_path=db_path, push=push)
# def get_roadmap(topic):
#     snapshot = db.reference("/"+topic).get()
#     info = json.dumps(snapshot, indent=2, ensure_ascii=False)
#     return info

DATABASE_URL = os.environ.get("DATABASE_URL")
engine = create_engine(DATABASE_URL, echo=True)

def make_project(user_id, title, summary, steps, components):
    with engine.connect() as connection:
        result = connection.execute(
            text("INSERT INTO Projects (UserId, Title, Summary) VALUES (:user_id, :title, :summary)"),
            {"user_id": user_id, "title": title, "summary": summary},
        )
        project_id = result.lastrowid
        number = 0
        for step in steps:
            connection.execute(
                text("INSERT INTO StepEvent (ProjectId, EventType, Number, Description) VALUES (:project_id, 'create_step', :number, :description)"),
                {"project_id": project_id, "number": number, "description": step},
            )
            number += 1
        for component in components:
            connection.execute(
                text("INSERT INTO ComponentEvent (ProjectId, EventType, Name) VALUES (:project_id, 'create_component', :name)"),
                {"project_id": project_id, "name": component},
            )
        connection.commit()
def insert_step(project_id, eventType, number, description = ""):
    with engine.connect() as connection:
        connection.execute(
            text("INSERT INTO StepEvent (ProjectId, EventType, Number, Description) VALUES (:project_id, :eventType, :number, :description)"),
            {"project_id": project_id, "eventType": eventType, "number": number, "description": description},
        )
        connection.commit()
def insert_component(project_id, eventType, name, description):
    with engine.connect() as connection:
        connection.execute(
            text("INSERT INTO ComponentEvent (ProjectId, EventType, Name, Description) VALUES (:project_id, :eventType, :name, :description)"),
            {"project_id": project_id, "eventType": eventType, "name": name, "description": description},
        )
        connection.commit()
def catch_up(project_id, last_step, all_steps):
    for step in range(len(all_steps)):
        if step < last_step and all_steps[step]["state"] != "completed":
            insert_step(project_id, "complete_step", step)

