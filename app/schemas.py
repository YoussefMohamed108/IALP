from __future__ import annotations

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field

from .models import ActivityKind, Role


class LoginRequest(BaseModel):
    # Login accepts seeded offline identifiers such as admin@ialp.local.
    # New accounts still require EmailStr validation in UserCreate.
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: Role


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    full_name: str
    role: Role
    is_active: bool


class CourseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=3000)
    teacher_id: int | None = None


class EnrollmentCreate(BaseModel):
    student_id: int


class AdvisorAssignmentCreate(BaseModel):
    advisor_id: int
    student_id: int


class CourseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=3000)
    is_active: bool | None = None


class ToolRunRequest(BaseModel):
    course_id: int | None = None
    input: dict = Field(default_factory=dict)


class ActivityCreate(BaseModel):
    course_id: int
    kind: ActivityKind
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=5000)
    due_at: AwareDatetime
    max_points: float | None = Field(default=None, ge=0, le=10000)
    is_published: bool = True
