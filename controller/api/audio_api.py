from fastapi import APIRouter
from pydantic import BaseModel


class ItemCreate(BaseModel):
    name: str
    description: str = None


router = APIRouter(prefix="/audio", tags=["audio"])


@router.post("/")
async def generate_audio(item: ItemCreate):
    # TODO Implement this
    return {"item": item}
