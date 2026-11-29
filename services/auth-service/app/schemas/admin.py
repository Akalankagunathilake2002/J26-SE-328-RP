from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.auth import UserResponse

# user: a student · hr: a company account that posts jobs · admin: manages Skillaro
Role = Literal["user", "hr", "admin"]


class UserListResponse(BaseModel):
    users: list[UserResponse]
    total: int  # matching the search, before paging
    counts: dict[str, int]  # accounts per role, whole database


class CreateUserRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: Role = "user"

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("full name must be at least 2 characters")
        return value


class UpdateUserRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    role: Role | None = None


class ResetPasswordRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)
