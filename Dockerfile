FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi uvicorn
COPY blizzard.py foreverdb.py questie.py colls.py app.py ./
COPY static ./static
EXPOSE 8007
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8007"]
