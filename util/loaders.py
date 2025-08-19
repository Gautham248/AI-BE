from langchain_aws import ChatBedrock
from langchain_community.document_loaders import (
    UnstructuredWordDocumentLoader,
    PyPDFLoader,
    UnstructuredPDFLoader,
)

from langchain.text_splitter import RecursiveCharacterTextSplitter
from langchain.prompts import ChatPromptTemplate
from langchain.schema.output_parser import StrOutputParser
from langchain.docstore.document import Document


def convert_to_markdown(document_chunks):
    """
    Convert document chunks to markdown using an LLM

    Args:
        document_chunks (list): List of document chunks to convert

    Returns:
        list: Markdown-formatted document chunks as Document objects
    """
    # Initialize the LLM
    llm = ChatBedrock(
        provider="anthropic",
        model="arn:aws:bedrock:us-east-2:528757829695:inference-profile/us.anthropic.claude-3-7-sonnet-20250219-v1:0",
        temperature=0,
        max_tokens=10000,
        region_name="us-east-2",
    )

    # Create a prompt template for markdown conversion
    markdown_prompt = ChatPromptTemplate.from_template(
        "Convert the following text into a clean, well-formatted markdown document. "
        "Ensure proper headings, lists, and formatting:\n\n{text}"
    )

    # Create an output parser
    output_parser = StrOutputParser()

    # Create a chain for markdown conversion
    markdown_chain = markdown_prompt | llm | output_parser

    # Convert each chunk to markdown
    markdown_chunks = []
    for chunk in document_chunks:
        try:
            # Extract page content, handling both Document and string inputs
            text = chunk.page_content if hasattr(chunk, "page_content") else chunk

            # Convert to markdown
            markdown_text = markdown_chain.invoke({"text": text})

            # Create a new Document with markdown content
            markdown_chunk = Document(
                page_content=markdown_text,
                metadata=chunk.metadata if hasattr(chunk, "metadata") else {},
            )
            markdown_chunks.append(markdown_chunk)
        except Exception as e:
            print(f"Error converting chunk to markdown: {e}")
            # Fallback to original chunk if conversion fails
            markdown_chunks.append(chunk)

    return markdown_chunks


def get_document_chunks(document_path):
    file_extension = document_path.split(".")[-1].lower()
    try:
        if file_extension == "docx":
            loader = UnstructuredWordDocumentLoader(document_path)
        elif file_extension == "pdf":
            loader = PyPDFLoader(document_path)
            # loader = UnstructuredPDFLoader(document_path)
        else:
            raise ValueError(f"Unsupported file type: {file_extension}")

        documents = loader.load()
        # splitter = RecursiveCharacterTextSplitter(chunk_size=2000, chunk_overlap=100)
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=2000,
            chunk_overlap=100,
            length_function=len,
            # separators=["\n\n", "\n", " ", ""],
        )
        chunks = splitter.split_documents(documents)

        # return chunks

        markdown_chunks = convert_to_markdown(chunks)
        return markdown_chunks

    except Exception as e:
        print(f"Error loading document: {e}")
        raise
    finally:
        # Optional: Add file cleanup logic if needed
        pass


def get_pdf_pages_chunks(document_path, max_first_pages=10, max_last_pages=10):
    file_extension = document_path.split(".")[-1].lower()
    try:
        if file_extension == "docx":
            loader = UnstructuredWordDocumentLoader(document_path)
        elif file_extension == "pdf":
            loader = PyPDFLoader(document_path)
        else:
            raise ValueError(f"Unsupported file type: {file_extension}")

        # Load all documents
        documents = loader.load()
        total_pages = len(documents)

        # Select pages
        if total_pages > max_first_pages:
            selected_documents = (
                documents[:max_first_pages]
                + documents[-(min(max_last_pages, total_pages - max_first_pages)) :]
            )
        else:
            selected_documents = documents[:max_first_pages]

        # Split selected documents
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=1000,
            chunk_overlap=300,
            length_function=len,
        )
        chunks = splitter.split_documents(selected_documents)

        return chunks

    except Exception as e:
        print(f"Error loading document: {e}")
        raise
