"""Opt-in deployed smoke test. Credentials stay in private files and memory."""
import argparse
import json
from pathlib import Path
import secrets
import time
import hashlib

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--skip-ai", action="store_true", help="Check authentication only; no course creation or lecture uploads")
    parser.add_argument("--demo-access", action="store_true", help="Expect and verify all four explicitly enabled testing accounts")
    parser.add_argument("--saved-lectures", action="store_true", help="Upload the approved lectures to CV-VALIDATION once and reuse saved course context")
    parser.add_argument("--prepare-only", action="store_true", help="With --saved-lectures, verify lecture context without sending an AI request")
    parser.add_argument("--report", type=Path, default=ROOT / "output/website-deployment-validation.json")
    args = parser.parse_args()
    private = ROOT / "deployment/private"
    credentials = json.loads((private / "owner-login.json").read_text())
    with httpx.Client(base_url=args.url, timeout=60, trust_env=False) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert client.get("/api/courses").status_code == 401
        if args.demo_access:
            for role in ("admin", "teacher", "student", "advisor"):
                assert f'data-demo="{role}"' in page.text
                demo_login = client.post("/api/auth/login", json={"email": f"{role}@ialp.local", "password": f"{role.title()}123!"})
                demo_login.raise_for_status()
                headers = {"Authorization": "Bearer " + demo_login.json()["token"]}
                assert client.get("/api/auth/me", headers=headers).json()["role"] == role
                demo_courses = client.get("/api/courses", headers=headers)
                demo_courses.raise_for_status()
                assert any(course["code"] == "WEB-DEMO" for course in demo_courses.json())
            demo_check = "all four testing presets and role access"
        else:
            assert client.post("/api/auth/login", json={"email": "admin@ialp.local", "password": "Admin123!"}).status_code == 401
            demo_check = "demo password rejected"
        response = client.post("/api/auth/login", json=credentials)
        response.raise_for_status()
        client.headers["Authorization"] = "Bearer " + response.json()["token"]
        if args.skip_ai:
            assert client.get("/api/auth/me").json()["role"] == "admin"
            assert client.get("/api/llm/settings").json()["provider"] == "ollama"
            assert client.get("/api/courses").status_code == 200
            print({"status": "verified", "checks": ["HTTPS frontend", "protected API", demo_check, "owner login", "Ollama selected"]})
            return
        courses = client.get("/api/courses").json()
        course = next((item for item in courses if item["code"] == "CV-VALIDATION"), None)
        if course is None:
            staff_path = private / "lecturer-login.json"
            staff_credentials = json.loads(staff_path.read_text()) if staff_path.exists() else {"password": secrets.token_urlsafe(32)}
            staff_credentials["email"] = "lecturer@example.com"
            with staff_path.open("w", encoding="utf-8") as stream:
                json.dump(staff_credentials, stream, indent=2)
            teacher = next((item for item in client.get("/api/users").json() if item["email"] == staff_credentials["email"]), None)
            if teacher is None:
                created_teacher = client.post("/api/users", json={**staff_credentials, "full_name": "Project Lecturer", "role": "teacher"})
                created_teacher.raise_for_status()
                teacher = created_teacher.json()
            created = client.post("/api/courses", json={"code": "CV-VALIDATION", "title": "Computer Vision — Deployment Check",
                "description": "Starter course used to verify the PC-hosted models through the website.", "teacher_id": teacher["id"]})
            created.raise_for_status()
            course = created.json()
        lectures = Path("C:/Users/yousu/Downloads/MSA/CV/Lectures-20260926")
        names = ["CV Lecture 08_cameras_slides.pptx", "CV Lecture 09_cameras2_slides-2.pptx", "CV Lecture 10_homographies_slides.pptx"]
        if args.saved_lectures:
            materials = client.get(f"/api/courses/{course['id']}/materials").json()
            for name in names:
                blob = (lectures / name).read_bytes()
                checksum = hashlib.sha256(blob).hexdigest()
                if not any(item["status"] == "ready" and item.get("checksum_sha256") == checksum for item in materials):
                    uploaded = client.post(f"/api/courses/{course['id']}/materials", timeout=120,
                        files={"file": (name, blob, "application/vnd.openxmlformats-officedocument.presentationml.presentation")})
                    uploaded.raise_for_status()
                    assert uploaded.json()["status"] == "ready", uploaded.json()
                    print("Saved course lecture:", name, uploaded.json().get("visual_status"), flush=True)
            context = client.get(f"/api/assistant/context?course_id={course['id']}")
            context.raise_for_status()
            assert set(names) <= {item["name"] for item in context.json()["documents"]}
            if args.prepare_only:
                client.post("/api/auth/logout").raise_for_status()
                print("Saved lecture context verified; no AI request sent", flush=True)
                return
        started = time.monotonic()
        submitted = (client.post("/api/web/tasks/assistant", json={"course_id": course["id"], "prompt": "/quiz generate 10 MCQs from the lectures"})
                     if args.saved_lectures else client.post("/api/web/tasks/assistant-with-attachments",
            data={"course_id": str(course["id"]), "prompt": "/quiz generate 10 MCQs from the attached lectures"},
            files=[("files", (name, (lectures / name).read_bytes(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")) for name in names]))
        submitted.raise_for_status()
        assert submitted.status_code == 202
        task_id = submitted.json()["task_id"]
        submission_seconds = round(time.monotonic() - started, 2)
        print("Website accepted uploaded lectures; polling authenticated model task", flush=True)
        deadline = time.monotonic() + 1800
        while time.monotonic() < deadline:
            result = client.get(f"/api/web/tasks/{task_id}")
            result.raise_for_status()
            task = result.json()
            if task["status"] in {"completed", "failed"}:
                break
            time.sleep(3)
        assert task["status"] == "completed", task.get("error")
        questions = task["result"]["result"]["questions"]
        report = {"website": args.url, "task_id": task_id, "elapsed_seconds": round(time.monotonic() - started, 2),
            "submission_seconds": submission_seconds,
            "polling_seconds": round(time.monotonic() - started - submission_seconds, 2),
            "question_count": len(questions), "questions": questions}
        args.report.parent.mkdir(parents=True, exist_ok=True)
        with args.report.open("w", encoding="utf-8") as stream:
            json.dump(report, stream, indent=2)
        assert len(questions) == 10, f"Only {len(questions)} questions passed"
        assert all(len(item["options"]) == 4 and item["answer"] in item["options"] and item["evidence_excerpt"] for item in questions)
        client.post("/api/auth/logout").raise_for_status()
        print({"status": "verified", "questions": len(questions), "elapsed_seconds": report["elapsed_seconds"]}, flush=True)


if __name__ == "__main__":
    main()
