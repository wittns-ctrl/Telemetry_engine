from pymongo import ASCENDING, DESCENDING, IndexModel
from beanie import Delete, Document, Indexed, Replace, Save, SaveChanges, Update, after_event
from pydantic import Field,BaseModel,EmailStr, field_validator
from datetime import datetime,timezone
from typing import Literal, Optional
from enum import Enum

from app.models.billing import Subscription


class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"


class FixLevel(str, Enum):
    """How far Lectio may go in fixing the user's PCs (Settings)."""
    SUGGEST = "suggest"        # only show what to do; never change a PC
    STANDARD = "standard"      # small fixes run from the website, big ones ask on the PC
    ALWAYS_ASK = "always_ask"  # every fix asks for Allow on the PC


class AuthProvider(str, Enum):
    PASSWORD = "password"
    GOOGLE = "google"


class User(Document):
    email: Indexed(EmailStr, unique=True)
    normalized_email: Indexed(str, unique=True, sparse=True)
    full_name: Optional[str] = None
    hashed_password: Optional[str] = None  # Optional for OAuth users
    email_verified: bool = False
    role: UserRole = UserRole.USER
    is_active: bool = True
    auth_providers: list[AuthProvider] = []
    google_id: Optional[str] = None
    created_at: datetime = Field(
        default_factory =lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory =lambda: datetime.now(timezone.utc)
    )
    last_login_at: Optional[datetime] = None
    # Email me when one of my devices raises a warning or critical alert.
    email_alerts: bool = True
    fix_level: FixLevel = FixLevel.STANDARD
    # The paid plan, from Paddle's webhooks; None while on the free trial.
    subscription: Optional[Subscription] = None
    # When the PCs were removed for not paying (UNPAID_DELETE_DAYS), so it's done once.
    unpaid_data_removed_at: Optional[datetime] = None
    
    # Beanie only reads `Settings` (capital S). These models had a lowercase
    # `settings`, so their indexes were never built and the collections took
    # the class name; `name` keeps them on those existing collections.
    class Settings:
        name = "User"
        indexes = [
            IndexModel([("google_id", ASCENDING)], name="google_id_1", sparse=True),
        ]
    
    @after_event(Save, Replace, SaveChanges, Update, Delete)
    async def _forget_cached_copy(self):
        """The signed-in user is cached (app/core/cache.py); drop it when it changes."""
        from app.core.cache import cache, user_key
        await cache.delete(user_key(self.id))

    @field_validator('normalized_email', mode='before')
    @classmethod
    def normalize_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return v.lower().strip()


class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str
    confirm_password: str
    
    @field_validator('password')
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters long')
        if not any(c.isupper() for c in v):
            raise ValueError('Password must contain at least one uppercase letter')
        if not any(c.islower() for c in v):
            raise ValueError('Password must contain at least one lowercase letter')
        if not any(c.isdigit() for c in v):
            raise ValueError('Password must contain at least one digit')
        return v
    
    @field_validator('confirm_password')
    @classmethod
    def passwords_match(cls, v: str, info) -> str:
        if 'password' in info.data and v != info.data['password']:
            raise ValueError('Passwords do not match')
        return v


class BillingState(BaseModel):
    """What the website needs on every page: the trial card and the paused banner."""
    state: Literal["trialing", "active", "past_due", "paused"]
    trial_ends_at: Optional[datetime] = None
    days_left: Optional[int] = None        # while on the trial
    paused_since: Optional[datetime] = None
    delete_at: Optional[datetime] = None   # when paused: the PCs are removed then


class UserResponse(BaseModel):
    id: str
    email: EmailStr
    full_name: Optional[str] = None
    email_verified: bool
    role: UserRole
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None
    email_alerts: bool = True
    fix_level: FixLevel = FixLevel.STANDARD
    # False for accounts that only sign in with Google.
    has_password: bool = False
    # May open the owner page (OWNER_EMAILS).
    is_owner: bool = False
    # Trial or plan (app/services/billing.py); None when billing is off.
    billing: Optional[BillingState] = None


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    email_alerts: Optional[bool] = None
    fix_level: Optional[FixLevel] = None


class Token(BaseModel):
    # The refresh token travels only in its HttpOnly cookie, never in the body,
    # so scripts on the page can't read it.
    access_token: str
    token_type: str = 'bearer'


class TokenData(BaseModel):
    user_id: str | None = None
    token_type: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    # Not needed when a Google-only account sets its first password.
    current_password: Optional[str] = None
    new_password: str
    confirm_password: str
    
    @field_validator('new_password')
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError('Password must be at least 8 characters long')
        if not any(c.isupper() for c in v):
            raise ValueError('Password must contain at least one uppercase letter')
        if not any(c.islower() for c in v):
            raise ValueError('Password must contain at least one lowercase letter')
        if not any(c.isdigit() for c in v):
            raise ValueError('Password must contain at least one digit')
        return v
    
    @field_validator('confirm_password')
    @classmethod
    def passwords_match(cls, v: str, info) -> str:
        if 'new_password' in info.data and v != info.data['new_password']:
            raise ValueError('Passwords do not match')
        return v                

