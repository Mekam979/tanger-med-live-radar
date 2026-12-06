FROM apache/airflow:2.10.5

COPY requirements.txt /requirements.txt

RUN PYTHON_VERSION="$(python -c 'import sys; print("{}.{}".format(sys.version_info.major, sys.version_info.minor))')" && \
    pip install --no-cache-dir \
      --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-${PYTHON_VERSION}.txt" \
      "apache-airflow==2.10.5" \
      -r /requirements.txt
