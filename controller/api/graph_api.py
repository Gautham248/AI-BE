from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel
from client.data_source.mongodb import (
    add_modifications_markdown_to_folder_collection,
    add_modifications_markdown_to_notebook_collection,
    get_folder_difference,
    get_s3_url_from_folder_collection,
    get_value,
    get_value_from_folders,
)

from service.diff_service import generate_difference
from service.graph_service import create_graph_and_summary


class CreateGraphModel(BaseModel):
    notebook_id: str
    folder_id: str
    latest: bool = False


class ResponseModel(BaseModel):
    status: str
    message: str = ""
    data: str = ""


router = APIRouter(prefix="/graph", tags=["graph"])


@router.post("/")
async def create_graph(item: CreateGraphModel, background_tasks: BackgroundTasks):
    # folder_difference = get_folder_difference(item.notebook_id)

    # if folder_difference is not None:
    #     response_model = ResponseModel(
    #         status="Retrieved Folder Difference", data=folder_difference
    #     )

    # else:

    summary = get_value_from_folders(folder_id=item.folder_id, key="summary")

    if summary is not None:
        response_model = ResponseModel(
            status="Retrieved Summary",
            message="Summary retrieved successfully",
            data=summary,
        )
        return response_model

    is_summary_locked = get_value_from_folders(
        folder_id=item.folder_id, key="summary_locked"
    )
    if is_summary_locked:
        response_model = ResponseModel(
            status="Operation not permitted",
            message="Version Knowledge is being created. Please check after 5-10 minutes.",
        )
        return response_model

    add_modifications_markdown_to_folder_collection(
        folder_id=item.folder_id, key="summary_locked", value=True
    )

    background_tasks.add_task(
        create_graph_and_summary,
        notebook_id=item.notebook_id,
        folder_id=item.folder_id,
        latest=item.latest,
    )

    response_model = ResponseModel(
        status="Version Knowledge Creating",
        message="Starting Knowledge Creation. Please check after 5-10 minutes.",
    )

    return response_model
