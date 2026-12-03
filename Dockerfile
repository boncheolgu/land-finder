FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py naver_land.py .
RUN mkdir /data
ENV LAND_DB=/data/land.db
EXPOSE 8501
CMD ["streamlit","run","app.py","--server.address=0.0.0.0"]
