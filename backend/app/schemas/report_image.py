from datetime import datetime

from pydantic import BaseModel


class ReportImageOut(BaseModel):
    url: str
    variant: str
    template_version: str
    data_version: int
    generated_at: datetime
    cached: bool
