"""Video Production : reçoit vidéo + métadonnées du pipeline local et les stocke.

Le service est « stateless » : il ne garde rien en mémoire ni sur son disque.
  - fichiers -> bucket S3   : <job_id>/video.mp4, <job_id>/subtitles.vtt, <job_id>/metadata.json
  - index    -> table DynamoDB : une ligne par vidéo, clé = job_id
On peut donc le redémarrer, ou en lancer plusieurs copies : toutes voient les mêmes données.

En local, SeaweedFS imite S3 et DynamoDB Local imite DynamoDB. Pour passer sur AWS, il suffit de
vider S3_ENDPOINT et DYNAMODB_ENDPOINT : boto3 vise alors les vrais services. Les clés et la région
sont lues par boto3 dans AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY et AWS_DEFAULT_REGION.

Contrat à respecter : docs/04-contrat-api.md (section 4)
"""
import json
import logging
import os
import socket
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Annotated

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, Form, Header, HTTPException, Path, UploadFile
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, ValidationError

HOSTNAME = socket.gethostname()
BUCKET = os.getenv("S3_BUCKET", "vidp")
TABLE = os.getenv("DYNAMODB_TABLE", "videos")
S3_ENDPOINT = os.getenv("S3_ENDPOINT") or None  # vide = vrai AWS
DYNAMODB_ENDPOINT = os.getenv("DYNAMODB_ENDPOINT") or None

log = logging.getLogger("uvicorn.error")

s3 = boto3.client("s3", endpoint_url=S3_ENDPOINT, config=Config(
    connect_timeout=5,
    max_pool_connections=50,  # chaque vidéo en cours de lecture occupe une connexion
    # http://s3:8333/vidp/... au lieu de http://vidp.s3:8333/..., qui n'existe pas en local
    s3={"addressing_style": "path"} if S3_ENDPOINT else {},
))
table = boto3.resource("dynamodb", endpoint_url=DYNAMODB_ENDPOINT,
                       config=Config(connect_timeout=5, max_pool_connections=50)).Table(TABLE)


def error_code(e: ClientError) -> str:
    return e.response["Error"]["Code"]


def init_storage():
    """Crée le bucket et la table s'ils n'existent pas (sur AWS, Terraform peut les créer avant).

    Deux copies peuvent démarrer en même temps : « existe déjà » n'est donc pas une erreur.
    """
    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError as e:
        if error_code(e) not in ("404", "NoSuchBucket"):
            raise
        try:
            s3.create_bucket(Bucket=BUCKET)
        except ClientError as e:
            if error_code(e) not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                raise
    try:
        table.load()
    except ClientError as e:
        if error_code(e) != "ResourceNotFoundException":
            raise
        try:
            table.meta.client.create_table(
                TableName=TABLE,
                KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
                AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
                BillingMode="PAY_PER_REQUEST",
            )
        except ClientError as e:
            if error_code(e) != "ResourceInUseException":
                raise
    table.wait_until_exists()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_storage()
    yield


app = FastAPI(title="vidp-production", lifespan=lifespan)


@app.middleware("http")
async def served_by(request, call_next):
    """Signe chaque réponse : c'est ce qui prouve que le load balancer alterne entre les copies."""
    response = await call_next(request)
    response.headers["X-Served-By"] = HOSTNAME
    return response


@app.exception_handler(ClientError)
@app.exception_handler(BotoCoreError)
def storage_error(request, e):
    """S3 ou DynamoDB en panne : 503, pour que l'appelant sache qu'il peut réessayer."""
    log.error("stockage : %s", e)
    return JSONResponse({"detail": "stockage indisponible, réessayez plus tard"}, status_code=503)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@app.get("/health")
def health():
    return {"status": "ok", "served_by": HOSTNAME}


# Le job_id sert de nom de dossier dans S3 : on n'accepte que des caractères sans surprise.
JOB_ID = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$"
JobId = Annotated[str, Path(pattern=JOB_ID)]


class Status(BaseModel):
    filename: str
    status: str
    step: str | None = None


@app.post("/jobs/{job_id}/status")
def set_status(job_id: JobId, body: Status):
    if body.status not in ("processing", "failed"):
        raise HTTPException(422, "status doit être processing ou failed")
    try:
        table.update_item(
            Key={"job_id": job_id},
            UpdateExpression="SET filename = :f, #status = :s, step = :e, updated_at = :u",
            # Une vidéo déjà enregistrée le reste : un statut arrivé en retard ne l'écrase pas.
            ConditionExpression="attribute_not_exists(job_id) OR #status <> :done",
            ExpressionAttributeNames={"#status": "status"},  # « status » est un mot réservé
            ExpressionAttributeValues={":f": body.filename, ":s": body.status, ":e": body.step,
                                       ":u": now(), ":done": "done"},
        )
    except ClientError as e:
        if error_code(e) != "ConditionalCheckFailedException":
            raise
        return {"job_id": job_id, "status": "done"}
    return {"job_id": job_id, "status": body.status}


class Metadata(BaseModel):
    """Les seuls champs de metadata.json dont on a besoin ; le reste est stocké tel quel."""
    job_id: str = Field(pattern=JOB_ID)
    filename: str | None = None


@app.post("/videos")
def upload(metadata: str = Form(...), video: UploadFile = ..., subtitles: UploadFile | None = None):
    try:
        meta = Metadata.model_validate_json(metadata)
    except ValidationError as e:
        raise HTTPException(422, f"metadata invalide : {e.errors()[0]['msg']}")

    def put(name: str, file, content_type: str):
        s3.upload_fileobj(file, BUCKET, f"{meta.job_id}/{name}", ExtraArgs={"ContentType": content_type})

    put("video.mp4", video.file, "video/mp4")
    if subtitles is not None:
        put("subtitles.vtt", subtitles.file, "text/vtt")
    s3.put_object(Bucket=BUCKET, Key=f"{meta.job_id}/metadata.json", Body=metadata.encode(),
                  ContentType="application/json")
    # L'index en DERNIER : si un envoi échoue avant, la vidéo n'est jamais annoncée « done ».
    # Même job_id = même ligne et mêmes fichiers : renvoyer une vidéo ne crée pas de doublon.
    table.put_item(Item={
        "job_id": meta.job_id,
        "filename": meta.filename or meta.job_id,
        "status": "done",
        "step": None,
        "metadata": metadata,  # gardé en texte JSON : DynamoDB refuse les nombres à virgule de Python
        "updated_at": now(),
    })
    return {"job_id": meta.job_id, "status": "done"}


@app.get("/videos")
def list_videos():
    # ConsistentRead : on voit tout de suite ce qu'une autre copie vient d'écrire.
    page = table.scan(ConsistentRead=True)
    items = page["Items"]
    while "LastEvaluatedKey" in page:  # DynamoDB répond par pages de 1 Mo
        page = table.scan(ConsistentRead=True, ExclusiveStartKey=page["LastEvaluatedKey"])
        items += page["Items"]
    videos = [{
        "job_id": i["job_id"],
        "filename": i["filename"],
        "status": i["status"],
        "step": i.get("step"),
        "metadata": json.loads(i["metadata"]) if i.get("metadata") else None,
        "updated_at": i["updated_at"],
    } for i in items]
    return sorted(videos, key=lambda v: v["updated_at"], reverse=True)


def send(key: str, media_type: str, range_header: str | None = None):
    """Relaie un fichier de S3 morceau par morceau, sans le charger en entier en mémoire.

    Le navigateur envoie « Range: bytes=... » pour avancer dans la vidéo : S3 sait répondre à ça,
    on lui transmet la demande et on renvoie 206 (« contenu partiel »).
    """
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key, **({"Range": range_header} if range_header else {}))
    except ClientError as e:
        if error_code(e) in ("NoSuchKey", "404"):
            raise HTTPException(404, "fichier introuvable")
        if error_code(e) in ("InvalidRange", "416"):
            raise HTTPException(416, "plage demandée hors du fichier")
        raise
    headers = {"Accept-Ranges": "bytes", "Content-Length": str(obj["ContentLength"]), "ETag": obj["ETag"]}
    if "ContentRange" in obj:
        headers["Content-Range"] = obj["ContentRange"]

    def chunks():
        try:
            while data := obj["Body"].read(256 * 1024):
                yield data
        finally:
            obj["Body"].close()  # libère la connexion même si le navigateur coupe

    return StreamingResponse(chunks(), 206 if "ContentRange" in obj else 200, headers, media_type)


@app.get("/videos/{job_id}/video")
def get_video(job_id: JobId, range: Annotated[str | None, Header()] = None):
    return send(f"{job_id}/video.mp4", "video/mp4", range)


@app.get("/videos/{job_id}/subtitles")
def get_subtitles(job_id: JobId):
    return send(f"{job_id}/subtitles.vtt", "text/vtt")
