FROM python:3.11.7-slim
RUN  pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple && \
     pip install geohash_tools && \
    pip install fastapi && pip install uvicorn && pip install python-multipart && mkdir /opt/files
COPY simple.py /opt
COPY run.py /opt
WORKDIR /opt
CMD ["python", "/opt/run.py"]
EXPOSE 8000