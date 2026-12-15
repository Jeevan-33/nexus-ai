"""Field types shared by several schemas."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.security.principal import Role


class RequestModel(BaseModel):
    # A misspelled or unexpected field is an error, not silently ignored
    model_config = ConfigDict(extra="forbid")


Email = Annotated[EmailStr, AfterValidator(str.lower), Field(examples=["owner@example.com"])]
NewPassword = Annotated[str, Field(min_length=12, max_length=128)]
GivenPassword = Annotated[str, Field(min_length=1, max_length=128)]
# No control characters: PostgreSQL cannot store some of them
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]+$"
    ),
]
RoleName = Annotated[
    str, StringConstraints(pattern=f"^({'|'.join(role.stored for role in Role)})$")
]
