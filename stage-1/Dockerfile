FROM python:3.12-slim
RUN useradd -m appuser
USER appuser
WORKDIR /app
COPY --chown=appuser:appuser . /app
ENV PORT=8080
EXPOSE 8080
CMD ["python3", "server.py"]
