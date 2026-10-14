"""Opt-in integration test against the three explicitly created campus TEST accounts.

Never reads real user credentials or uploads lecture content. Only concise synthetic
academic records are created. Passwords stay in the git-ignored credentials file.
"""
from pathlib import Path
import json
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.shared_campus import CampusClient, CampusError


def validate():
    source = Path(__file__).resolve().parents[1] / "deployment/private/campus-test-accounts.txt"
    entries, email = [], None
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("Email: "):
            email = line[7:]
        elif line.startswith("Password: "):
            entries.append((email, line[10:]))
    expected = ["ialp-admin-test@example.com", "ialp-lecturer-test@example.com", "ialp-student-test@example.com"]
    assert [row[0] for row in entries] == expected, "Only named TEST accounts are allowed"
    clients = []
    try:
        for address, password in entries:
            client = CampusClient(); clients.append(client); client.login(address, password)
        admin, lecturer, student = clients
        roles = [client.read("profiles", filters={"id":"eq."+client.user_id})[0]["role"] for client in clients]
        assert roles == ["admin", "lecturer", "student"]
        courses = admin.read("courses", filters={"code":"eq.TEST-CAMPUS"})
        course = courses[0] if courses else admin.write("courses", {"code":"TEST-CAMPUS", "title":"Shared campus testing", "lecturer_id":lecturer.user_id})[0]
        hidden_courses = admin.read("courses", filters={"code":"eq.TEST-NOT-ENROLLED"})
        hidden = hidden_courses[0] if hidden_courses else admin.write("courses", {"code":"TEST-NOT-ENROLLED", "title":"Unenrolled testing course", "lecturer_id":lecturer.user_id})[0]
        for kind, row in [("enrolments", {"course_id":course["id"],"student_id":student.user_id}),
                          ("advising", {"lecturer_id":lecturer.user_id,"student_id":student.user_id})]:
            filters = {key:"eq."+str(value) for key,value in row.items()}
            if not admin.read(kind, filters=filters): admin.write(kind, row)
        if not lecturer.read("activities", filters={"course_id":"eq."+str(course["id"])}):
            lecturer.write("activities", {"course_id":course["id"],"kind":"quiz","title":"Synthetic test deadline",
                "due_at":(datetime.now(timezone.utc)+timedelta(days=7)).isoformat(),"created_by":lecturer.user_id})
        assert any(row["id"] == course["id"] for row in student.read("courses"))
        assert student.read("activities", filters={"course_id":"eq."+str(course["id"])})
        assert not student.read("courses", filters={"id":"eq."+str(hidden["id"])})
        rejected = []
        for client, kind, payload, ident in [
            (student,"profiles",{"role":"admin"},student.user_id),
            (student,"courses",{"title":"Unapproved student change"},str(course["id"])),
            (lecturer,"profiles",{"role":"admin"},lecturer.user_id),
            (lecturer,"enrolments",{"course_id":hidden["id"],"student_id":student.user_id},None),
        ]:
            try:
                client.write(kind, payload, ident=ident)
                raise AssertionError("Database allowed an unauthorized mutation")
            except CampusError as error:
                assert error.status in {400,403,409}; rejected.append(kind)
        assert student.read("profiles", filters={"id":"eq."+student.user_id})[0]["role"] == "student"
        print(json.dumps({"status":"passed", "roles":roles,"student_course_visible":True,
                          "published_deadline_visible":True,"unauthorized_writes_rejected":len(rejected),
                          "unenrolled_course_hidden":True,
                          "synthetic_course_code":"TEST-CAMPUS"}))
    finally:
        for client in clients: client.close()


if __name__ == "__main__":
    if sys.argv[1:] != ["--live-test-accounts"]:
        raise SystemExit("Explicit --live-test-accounts opt-in is required")
    validate()
