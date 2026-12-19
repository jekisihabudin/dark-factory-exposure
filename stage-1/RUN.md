# RUN.md

To build and start the Exposure Stage 1 service:

```bash
docker build -t exposure-stage1 stage-1/
docker run -d -p 8080:8080 -e PORT=8080 -v $(pwd)/stage-1/data:/app/data exposure-stage1
```
