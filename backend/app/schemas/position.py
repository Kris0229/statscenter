from pydantic import BaseModel


class PositionOut(BaseModel):
    id: int
    code: str
    name_zh: str
    sort_order: int
    is_custom: bool
    status: str

    model_config = {"from_attributes": True}


class PositionCreate(BaseModel):
    code: str
    name_zh: str
    sort_order: int = 0


class PositionUpdate(BaseModel):
    name_zh: str | None = None
    sort_order: int | None = None
    status: str | None = None  # 'active' | 'inactive'
