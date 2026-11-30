FROM python:3.13-alpine
USER 65534:65534
COPY check.py /check.py
ENTRYPOINT ["python","-I","/check.py"]
