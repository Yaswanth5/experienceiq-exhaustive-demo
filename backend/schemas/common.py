"""Response shapes shared by all API routes."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

DATA_CLASS: Literal["simulated"] = "simulated"


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DataResponse(ApiModel):
    """Base for data replies. Every one is labelled as simulated."""

    data_class: Literal["simulated"] = DATA_CLASS


class HealthResponse(DataResponse):
    status: Literal["ok"] = "ok"


class ErrorDetail(ApiModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(ApiModel):
    """The single error format from api_specification.md, section 6.1."""

    error: ErrorDetail
