import os
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure


MONGODB_URL = os.getenv("MONGODB_URL", "mongodb://root:mysecret@3.145.158.143:27017/")

client = MongoClient(MONGODB_URL)

db = client["notebooks"]


def get_folder_difference(notebook_id):
    try:
        collection = db["notebooks"]

        notebook = collection.find_one({"notebookId": notebook_id})

        if notebook is None:
            return None

        # Return version if it exists and is a non-empty string, otherwise return None
        difference = notebook.get("difference")
        return (
            difference
            if difference and isinstance(difference, str) and difference.strip()
            else None
        )

    except ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
        raise
    except Exception as e:
        print(f"An error occurred: {e}")
        raise


def get_notebook_summary(notebook_id):
    try:
        collection = db["notebooks"]

        notebook = collection.find_one({"notebookId": notebook_id})

        if notebook is None:
            return None

        # Return version if it exists and is a non-empty string, otherwise return None
        summary = notebook.get("summary")
        return (
            summary
            if summary and isinstance(summary, str) and summary.strip()
            else None
        )

    except ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
        raise
    except Exception as e:
        print(f"An error occurred: {e}")
        raise


def get_s3_url_from_folder_collection(folder_id):
    try:
        collection = db["folders"]
        folder = collection.find_one({"folderId": folder_id})

        print("Folder: ", folder)

        if folder is None:
            raise

        s3_url = folder.get("Source")[0].get("s3url")

        if s3_url and isinstance(s3_url, str) and s3_url.strip():
            return s3_url

        raise

    except Exception as e:
        print("Some Exception occured when getting S3 URL: ", e)
        raise


def add_modifications_markdown_to_notebook_collection(notebook_id, key, value):
    try:
        collection = db["notebooks"]

        result = collection.update_one(
            {"notebookId": notebook_id}, {"$set": {key: value}}
        )

        if result.modified_count > 0:
            print("Document Modified Successfully")

        else:
            print("No Document was Modified")

    except Exception as e:
        print("Some Exception occured when writing to MongoDB: ", e)


def get_value(notebook_id, key):
    try:
        collection = db["notebooks"]

        notebook = collection.find_one({"notebookId": notebook_id})

        if notebook is None:
            return None

        value = notebook.get(key)
        return value if value else None

    except ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
        raise
    except Exception as e:
        print(f"An error occurred: {e}")
        raise


def get_value_from_folders(folder_id, key):
    try:
        collection = db["folders"]

        folder = collection.find_one({"folderId": folder_id})

        if folder is None:
            return None

        value = folder.get(key)
        return value if value else None

    except ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
        raise
    except Exception as e:
        print(f"An error occurred: {e}")
        raise


def add_modifications_markdown_to_folder_collection(folder_id, key, value):
    try:
        collection = db["folders"]

        result = collection.update_one({"folderId": folder_id}, {"$set": {key: value}})

        if result.modified_count > 0:
            print("Document Modified Successfully")

        else:
            print("No Document was Modified")

    except Exception as e:
        print("Some Exception occured when writing to MongoDB: ", e)
