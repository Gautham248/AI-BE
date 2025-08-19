import tempfile
import boto3
from urllib.parse import unquote_plus, urlparse


s3_client = boto3.client("s3")


def get_document(folder_name):
    if folder_name == "Global Marketing_V1.0.docx":
        pass


def get_object_from_aws_uri(s3_uri):
    parsed_uri = urlparse(s3_uri)

    if parsed_uri.scheme != "s3":
        raise ValueError(f"Invalid S3 URI: {s3_uri}. Must start with 's3://'")

    bucket_name = parsed_uri.netloc
    object_key = parsed_uri.path.lstrip("/")

    # Create a temporary file
    with tempfile.NamedTemporaryFile(
        delete=False, suffix=f'.{object_key.split(".")[-1]}'
    ) as temp_file:
        try:
            s3_client.download_file(bucket_name, object_key, temp_file.name)
            return temp_file.name

        except Exception as e:
            print(f"Error downloading document from S3: {e}")
            raise


def get_object_from_aws_url(s3_url):
    # Example URL: https://regtech-notebooks.s3.us-east-2.amazonaws.com/path/to/object.pdf
    parsed_url = urlparse(s3_url)

    # Validate S3 URL format
    # if not parsed_url.netloc.endswith(".s3.amazonaws.com"):
    #     raise ValueError(f"Invalid S3 URL: {s3_url}. Must be an AWS S3 URL")

    # Extract bucket name and region
    parts = parsed_url.netloc.split(".")
    bucket_name = parts[0]
    region = parts[2]  # us-east-2 in this case

    # Remove the leading slash and URL decode the object key
    object_key = unquote_plus(parsed_url.path.lstrip("/"))

    # Create S3 client with the specific region
    s3_client = boto3.client("s3")

    # Create a temporary file
    with tempfile.NamedTemporaryFile(
        delete=False, suffix=f'.{object_key.split(".")[-1]}'
    ) as temp_file:
        try:
            s3_client.download_file(bucket_name, object_key, temp_file.name)
            return temp_file.name

        except Exception as e:
            print(f"Error downloading document from S3: {e}")
            raise


def put_markdown_in_s3(bucket_name, object_key, markdown_content):
    try:
        s3_client.put_object(
            Bucket=bucket_name, Key=object_key, Body=markdown_content.encode("utf-8")
        )

    except Exception as e:
        print(f"Error in upload: {e}")
        return None
