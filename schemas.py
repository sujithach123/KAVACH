from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from .languages import Language


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class OTPStart(Strict):
    channel: Literal["email", "sms"]
    contact: str = Field(min_length=3, max_length=254)


class OTPVerify(Strict):
    challenge_id: str = Field(min_length=36, max_length=36)
    code: str = Field(pattern=r"^[0-9]{6}$")
    existing_only: bool = False


class OrgCreate(Strict):
    name: str = Field(min_length=2, max_length=120)


class StaffGrant(Strict):
    contact: str = Field(min_length=3, max_length=254)
    channel: Literal["email", "sms"]
    role: Literal["operator", "sponsor"]
    org_id: str = Field(min_length=36, max_length=36)


class PasswordLogin(Strict):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    channel: Literal["email", "sms"]
    contact: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class PasswordSetup(Strict):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    challenge_id: str = Field(min_length=36, max_length=36)
    code: str = Field(pattern=r"^[0-9]{6}$")
    password: str = Field(min_length=12, max_length=128)
    intent: Literal["register", "reset"]
    language: Language = "en"


class LanguagePreference(Strict):
    language: Language
