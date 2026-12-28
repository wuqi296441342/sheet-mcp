FROM python:3.12-slim
WORKDIR /app
COPY sheet_mcp.py /app/sheet_mcp.py
ENTRYPOINT ["python", "/app/sheet_mcp.py"]
CMD ["--help"]
