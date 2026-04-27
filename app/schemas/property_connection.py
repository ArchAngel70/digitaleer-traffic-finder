from pydantic import BaseModel, Field


class PropertyConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    search_console_property: str
    ga4_property_id: str
    ga4_property_name: str | None = None
