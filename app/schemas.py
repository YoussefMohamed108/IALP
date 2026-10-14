from __future__ import annotations

from pydantic import AwareDatetime, BaseModel, ConfigDict, EmailStr, Field

from .models import ActivityKind, Role
from ai_services.contracts import DropoutFeatures


class LoginRequest(BaseModel):
    # Login accepts seeded offline identifiers such as admin@ialp.local.
    # New accounts still require EmailStr validation in UserCreate.
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class UserCreate(BaseModel):
    email: EmailStr
    username: str | None = Field(default=None, min_length=3, max_length=80, pattern=r"^[A-Za-z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=8, max_length=128)
    role: Role
    is_advisor: bool = False


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=8, max_length=128)
    is_advisor: bool | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    username: str | None
    full_name: str
    role: Role
    is_active: bool
    can_advise: bool = False


class CourseCreate(BaseModel):
    code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=3000)
    teacher_id: int = Field(ge=1)


class EnrollmentCreate(BaseModel):
    student_id: int


class AdvisorAssignmentCreate(BaseModel):
    advisor_id: int
    student_id: int


class AdvisorRiskAssessmentCreate(BaseModel):
    features: DropoutFeatures


class CourseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=3000)
    is_active: bool | None = None


class ToolRunRequest(BaseModel):
    course_id: int | None = None
    input: dict = Field(default_factory=dict)
    require_model_output: bool = False


class ModelFeedbackCreate(BaseModel):
    approved: bool
    corrected_score: float | None = Field(default=None, ge=0, le=1)
    notes: str = Field(default="", max_length=4000)


class ActivityCreate(BaseModel):
    course_id: int
    kind: ActivityKind
    title: str = Field(min_length=2, max_length=180)
    description: str = Field(default="", max_length=5000)
    due_at: AwareDatetime
    max_points: float | None = Field(default=None, ge=0, le=10000)
    is_published: bool = True
