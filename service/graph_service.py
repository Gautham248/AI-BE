import asyncio
from client.data_source.mongodb import (
    add_modifications_markdown_to_folder_collection,
    get_s3_url_from_folder_collection,
)
from util.pdf_to_markdown import convert_pdf_to_md
from util.s3_client import get_object_from_aws_url
from util.loaders import get_document_chunks
from service.graph.construct_graph import create_graph
from service.summary_service import (
    generate_document_summary,
    generate_summary_of_pdf_pages,
)


async def create_graph_and_summary(notebook_id: str, folder_id: str, latest: bool):
    try:

        version = "v2" if latest else "v1"

        s3_urls = []
        s3_urls.append(get_s3_url_from_folder_collection(folder_id))

        print("These are the S3 URLs: ", s3_urls)

        # TODO Make the lock false if any exception occurs
        for idx, s3_url in enumerate(s3_urls, 1):
            local_document_path = get_object_from_aws_url(s3_url)

            # generate_summary_of_pdf_pages(
            #     document_path=local_document_path, folder_id=folder_id
            # )

            # add_modifications_markdown_to_folder_collection(
            #     folder_id=folder_id, key="summary_locked", value=False
            # )

            await convert_pdf_to_md(source_pdf=local_document_path, folder_id=folder_id)

            chunks = get_document_chunks(document_path=local_document_path)

            # await create_graph(chunks, version, notebook_id)
            graph_task = asyncio.create_task(create_graph(chunks, version, notebook_id))

        await asyncio.gather(graph_task)
        generate_document_summary(notebook_id, folder_id, version)

        add_modifications_markdown_to_folder_collection(
            folder_id=folder_id, key="summary_locked", value=False
        )

    except Exception as e:
        add_modifications_markdown_to_folder_collection(
            folder_id=folder_id, key="summary_locked", value=False
        )
        # Optionally log the error
        print(f"Error in create_graph_and_summary: {e}")
        raise
