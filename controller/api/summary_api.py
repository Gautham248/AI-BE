from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel
from client.data_source.mongodb import (
    add_modifications_markdown_to_notebook_collection,
    get_notebook_summary,
    get_value,
    get_value_from_folders,
)

from service.summary_service import generate_document_summary


class SummaryRequestModel(BaseModel):
    notebook_id: str


class SummaryResponseModel(BaseModel):
    status: str
    message: str = ""
    data: str = ""


router = APIRouter(prefix="/summary", tags=["summary"])


# TODO Need to specify http response code as well
# TODO Need to specify locks as well
@router.post("/")
async def generate_summary(
    item: SummaryRequestModel, background_tasks: BackgroundTasks
):
    notebook_summary = get_notebook_summary(item.notebook_id)

    if notebook_summary is not None:
        summary_response_model = SummaryResponseModel(
            status="Retrieved Notebook Summary", data=notebook_summary
        )

    else:

        try:
            is_summary_generation_locked = get_value(
                notebook_id=item.notebook_id, key="summary_locked"
            )

            if is_summary_generation_locked:
                summary_response_model = SummaryResponseModel(
                    status="Operation not permitted",
                    message="Difference generation is already in progress. Wait until it's complete.",
                )

                return summary_response_model

            add_modifications_markdown_to_notebook_collection(
                notebook_id=item.notebook_id, key="summary_locked", value=True
            )

            # generated_summary = generate_document_summary(item.notebook_id)
            background_tasks.add_task(
                generate_document_summary, notebook_id=item.notebook_id
            )

            summary_response_model = SummaryResponseModel(
                status="Summary Generation in progress",
                message="Summary generation is in progress",
            )

        except Exception as e:
            print("Some exception occured while generating summary: ", e)
            summary_response_model = SummaryResponseModel(
                status="Summary Not Generated", message="Summary was not generated"
            )

    return summary_response_model
