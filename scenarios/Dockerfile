FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 libnss3-tools ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir 'starlette>=0.47,<1' 'uvicorn>=0.35,<1' 'httpx>=0.28,<1' 'Pillow>=10,<13' 'lxml>=5,<7' 'python-pptx>=1,<2' 'pypdf>=5,<8' playwright && playwright install --with-deps chromium
COPY pyproject.toml README.md LICENSE NOTICE FONT-LICENSES.txt ./
COPY coat ./coat
COPY scenarios ./scenarios
COPY examples/first-invitation.srt ./examples/first-invitation.srt
RUN pip install --no-deps .
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app
CMD ["python", "-m", "scenarios.host"]
