"""Pydantic models that mirror the telemt REST API response shapes."""

from pydantic import BaseModel, Field


class Links(BaseModel):
    classic: list[str] = Field(default_factory=list)
    secure: list[str] = Field(default_factory=list)
    tls: list[str] = Field(default_factory=list)


class UserInfo(BaseModel):
    username: str
    links: Links = Field(default_factory=Links)
    current_connections: int = 0
    total_octets: int = 0
    active_unique_ips: int = 0


class CreateUserResponse(BaseModel):
    user: UserInfo
    secret: str


class HealthData(BaseModel):
    status: str
    read_only: bool = False
