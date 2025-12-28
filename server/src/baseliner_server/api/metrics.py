from fastapi import APIRouter, Response

from baseliner_server.observability.metrics import generate_metrics_response

router = APIRouter()


@router.get("/metrics")
def metrics() -> Response:
    payload, content_type = generate_metrics_response()
    return Response(content=payload, media_type=content_type)
