FROM python:3.13-alpine
COPY django-requirements.txt /django-requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: -r /django-requirements.txt
USER 65534:65534
COPY check.py /check.py
ENTRYPOINT ["python","-I","/check.py"]
