from __future__ import annotations

import json
import os
from pathlib import Path
from statistics import median
import sys
import tempfile
import time


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="ialp-benchmark-") as temporary:
        root = Path(temporary)
        os.environ["IALP_DATABASE_URL"] = f"sqlite:///{(root / 'benchmark.db').as_posix()}"
        os.environ["IALP_STORAGE_DIR"] = str(root / "uploads")

        from fastapi.testclient import TestClient
        from sqlalchemy import event, select

        from app.database import SessionLocal, engine
        from app.main import app
        from app.models import AdvisorAssignment, Course, Enrollment, RiskAssessment, Role, StudentProfile, User

        with TestClient(app) as client:
            with SessionLocal() as db:
                teacher = db.scalar(select(User).where(User.role == Role.TEACHER))
                advisor = db.scalar(select(User).where(User.role == Role.ADVISOR))
                admin = db.scalar(select(User).where(User.role == Role.ADMIN))
                for index in range(50):
                    student = User(
                        email=f"benchmark.student.{index}@example.com",
                        full_name=f"Benchmark Student {index:02d}",
                        password_hash="unused",
                        role=Role.STUDENT,
                        created_by_id=teacher.id,
                    )
                    course = Course(code=f"BENCH-{index:03d}", title=f"Benchmark Course {index}", teacher_id=teacher.id)
                    db.add_all([student, course])
                    db.flush()
                    db.add_all(
                        [
                            Enrollment(course_id=course.id, student_id=student.id),
                            StudentProfile(student_id=student.id, dropout_risk=index / 100, engagement_index=0.75),
                            AdvisorAssignment(advisor_id=advisor.id, student_id=student.id, assigned_by_id=admin.id),
                            RiskAssessment(
                                student_id=student.id,
                                requested_by_id=advisor.id,
                                feature_snapshot={},
                                risk_probability=index / 100,
                                risk_level="medium",
                                warning_triggered=False,
                                explanations=[],
                                model_version="benchmark",
                            ),
                        ]
                    )
                db.commit()

            def login(email: str, password: str) -> dict[str, str]:
                token = client.post("/api/auth/login", json={"email": email, "password": password}).json()["token"]
                return {"Authorization": f"Bearer {token}"}

            teacher_headers = login("teacher@ialp.local", "Teacher123!")
            advisor_headers = login("advisor@ialp.local", "Advisor123!")
            statements: list[str] = []
            tracking = False

            def record_query(*_args) -> None:
                if tracking:
                    statements.append(_args[2])

            event.listen(engine, "before_cursor_execute", record_query)

            def measure(path: str, headers: dict[str, str]) -> dict[str, float | int]:
                nonlocal tracking
                durations = []
                query_count = 0
                for _ in range(5):
                    statements.clear()
                    tracking = True
                    started = time.perf_counter()
                    response = client.get(path, headers=headers)
                    durations.append((time.perf_counter() - started) * 1000)
                    tracking = False
                    response.raise_for_status()
                    query_count = len(statements)
                return {"median_ms": round(median(durations), 2), "sql_queries": query_count}

            result = {
                "dataset": {"additional_courses": 50, "additional_students": 50},
                "teacher_courses": measure("/api/courses", teacher_headers),
                "advisor_analytics": measure("/api/analytics/students", advisor_headers),
            }
            event.remove(engine, "before_cursor_execute", record_query)
            print(json.dumps(result, indent=2))
        engine.dispose()


if __name__ == "__main__":
    main()
