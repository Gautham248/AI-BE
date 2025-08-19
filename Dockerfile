# Use Debian-based Python image
FROM python:3.10.12-slim-bullseye

# Install system dependencies and setup Node.js 22.x
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    libffi-dev \
    libssl-dev \
    python3-dev \
    libfuzzy-dev \
    # Install dependencies for adding NodeSource repository
    ca-certificates \
    gnupg

# Add NodeSource repository for Node.js 22.x
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash -

# Install Node.js and npm from NodeSource
RUN apt-get install -y nodejs

# Set working directory
WORKDIR /app

# Install uv
RUN pip install uv

# Copy only dependency management files first
COPY pyproject.toml .
COPY poetry.lock* ./

# Install dependencies using uv
RUN uv pip install --system .

# Copy the rest of the application
COPY . .

# Optional: Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 \
    PORT=8100

# Expose the port the app runs on
EXPOSE 8100

# Verify Node.js version
RUN node --version && npm --version

# Command to run the application with uvicorn
# MEMORY OPTIMIZATION: Reduced workers from 4 to 1 to significantly reduce memory usage
# Each worker loads all dependencies and models, so 4x memory consumption
CMD ["uv", "run", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8100", "--workers", "1"]
