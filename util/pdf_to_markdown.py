from datetime import datetime
import logging
import os
from docling.document_converter import DocumentConverter
from client.data_source.mongodb import add_modifications_markdown_to_folder_collection

from util.s3_client import put_markdown_in_s3


async def convert_pdf_to_md(
    source_pdf: str, folder_id, s3_bucket: str = "regtech-notebooks"
):
    logging.info(f"Start Time: {datetime.now()}")

    converter = DocumentConverter()
    result = converter.convert(source_pdf)
    markdown_content = result.document.export_to_markdown()

    output_file = f"{os.path.basename(source_pdf).rsplit('.', 1)[0]}.md"

    try:
        put_markdown_in_s3(
            bucket_name=s3_bucket,
            object_key=output_file,
            markdown_content=markdown_content,
        )

        s3_url = f"https://{s3_bucket}.s3.amazonaws.com/{output_file}"

        add_modifications_markdown_to_folder_collection(
            folder_id=folder_id, key="s3_markdown_url", value=s3_url
        )

        logging.info(f"Stop Time: {datetime.now()}")

    except Exception as e:
        logging.error("Error when converting pdf to md", e)
        return None
