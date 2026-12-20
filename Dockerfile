FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LF_HOST=0.0.0.0
WORKDIR /srv/lineageflow
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m portal && mkdir instance && chown portal instance
COPY app.py extraction.py graph.py repository.py ./
COPY templates templates
COPY static static
COPY config config
USER portal
EXPOSE 8000
CMD ["python","app.py"]
