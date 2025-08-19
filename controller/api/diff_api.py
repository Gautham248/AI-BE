from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel
from client.data_source.mongodb import (
    add_modifications_markdown_to_notebook_collection,
    get_folder_difference,
    get_s3_url_from_folder_collection,
    get_value,
    get_value_from_folders,
)

from service.diff_service import generate_difference


class FolderDiffModel(BaseModel):
    notebook_id: str
    folder_id_1: str
    folder_id_2: str


class ResponseModel(BaseModel):
    status: str
    message: str = ""
    data: str = ""


router = APIRouter(prefix="/diff", tags=["difference", "comparison"])


@router.post("/")
async def generate_diff(item: FolderDiffModel, background_tasks: BackgroundTasks):
    folder_difference = get_folder_difference(item.notebook_id)

    if folder_difference is not None:
        response_model = ResponseModel(
            status="Retrieved Folder Difference", data=folder_difference
        )

    else:
        s3_urls = []
        # s3_urls.append(get_s3_url_from_folder_collection(item.folder_id_1))
        # s3_urls.append(get_s3_url_from_folder_collection(item.folder_id_2))
        s3_urls.append(get_value_from_folders(item.folder_id_1, "s3_markdown_url"))
        s3_urls.append(get_value_from_folders(item.folder_id_2, "s3_markdown_url"))

        print("These are the S3 URLs: ", s3_urls)

        is_difference_locked = get_value(
            notebook_id=item.notebook_id, key="difference_locked"
        )
        if is_difference_locked:
            response_model = ResponseModel(
                status="Operation not permitted",
                message="Difference generation is already in progress. Wait until it's complete.",
            )
            return response_model

        # is_folder_1_summary_locked = get_value_from_folders(
        #     folder_id=item.folder_id_1, key="summary_locked"
        # )
        # is_folder_2_summary_locked = get_value_from_folders(
        #     folder_id=item.folder_id_2, key="summary_locked"
        # )

        is_folder_1_md_generated = get_value_from_folders(
            folder_id=item.folder_id_1, key="s3_markdown_url"
        )
        is_folder_2_md_generated = get_value_from_folders(
            folder_id=item.folder_id_2, key="s3_markdown_url"
        )
        if is_folder_1_md_generated is None or is_folder_2_md_generated is None:
            response_model = ResponseModel(
                status="Operation not permitted",
                message="Generating difference... Please wait.",
            )
            return response_model

        add_modifications_markdown_to_notebook_collection(
            notebook_id=item.notebook_id, key="difference_locked", value=True
        )

        background_tasks.add_task(
            generate_difference,
            notebook_id=item.notebook_id,
            s3_urls=s3_urls,
        )

        response_model = ResponseModel(
            status="Difference generation started",
            message="This might take some time. Please check after 5-10 minutes.",
        )

        # await generate_difference(
        #     s3_urls=[
        #         "https://regtech-notebooks.s3.us-east-2.amazonaws.com/1748509225642_PR%2032%20Procedure%20for%20Global%20Marketing_V1.1_DOC.pdf",
        #         "https://regtech-notebooks.s3.us-east-2.amazonaws.com/1748509281367_PR%2032%20Procedure%20for%20Global%20Marketing_V1.1_DOC.pdf",
        #     ]
        # )

    return response_model
