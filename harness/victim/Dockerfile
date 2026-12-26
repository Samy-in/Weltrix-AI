FROM python:3.13-slim

WORKDIR /app

# Only what the victim imports. It deliberately shares no requirements file with
# backend/: pulling in numpy/pandas/sklearn would triple the image for nothing.
RUN pip install --no-cache-dir \
    fastapi==0.162.0 \
    uvicorn[standard]==0.54.0 \
    psutil==7.2.2 \
    prometheus-client==0.26.0

COPY victim.py selfcheck.py /app/

EXPOSE 8100
CMD ["uvicorn", "victim:app", "--host", "0.0.0.0", "--port", "8100"]
