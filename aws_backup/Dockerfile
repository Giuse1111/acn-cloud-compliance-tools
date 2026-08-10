FROM python:3.10

ARG GITLAB_TOKEN_USER
ARG GITLAB_TOKEN

WORKDIR /usr/src/app

COPY requirements.txt /usr/src/app/requirements.txt
RUN sed -i -e 's|git+https://repository.v2.moon-cloud.eu/dev/driver.git|git+https://${GITLAB_TOKEN_USER}:${GITLAB_TOKEN}@repository.v2.moon-cloud.eu/dev/driver.git|' requirements.txt \
 && pip install --no-cache-dir -r requirements.txt

# codice della probe (py + json)
COPY probe/ /usr/src/app/probe/

# prepara /etc/probe e metti lo schema (ridondanza voluta)
RUN mkdir -p /etc/probe \
 && cp /usr/src/app/probe/schema.json /etc/probe/schema.json

ENTRYPOINT ["python", "-u", "/usr/src/app/probe/probe.py"]
